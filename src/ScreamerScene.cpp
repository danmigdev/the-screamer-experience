#include "ScreamerScene.h"
#include "FrontLampPanel.h"
#include "MountainCoverage.h"
#include "RearLampPanel.h"
#include "S1Profile.h" // moving scenery view depths
#include "S1RaceCars.h" // SmoothCarNormals
#include "S1RaceGrid.h"
#include "S2Chase.h"
#include "S2DrivingView.h"
#include "S2Canopy.h"
#include "S2Instruments.h"
#include "S2Bonnet.h"
#include "S1RivalLine.h"
#include "S1Paint.h"
#include "S2Lighting.h"
#include "S2Portal.h"
#include "S2StreetLamps.h"
#include "S2Trees.h"
#include "S2TreeClearance.h"
#include "Json.h"
#include "WheelArch.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <unordered_map>

using namespace DirectX;

namespace
{
struct Reader
{
    const std::vector<uint8_t>& d;
    size_t p = 0;
    bool ok = true;

    void Bytes(void* dst, size_t n)
    {
        if (!ok || p + n > d.size())
        {
            ok = false;
            return;
        }
        std::memcpy(dst, d.data() + p, n);
        p += n;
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

XMMATRIX FrameMatrix(XMVECTOR right, XMVECTOR up, XMVECTOR fwd, XMVECTOR pos)
{
    XMMATRIX m;
    m.r[0] = XMVectorSetW(right, 0.0f);
    m.r[1] = XMVectorSetW(up, 0.0f);
    m.r[2] = XMVectorSetW(fwd, 0.0f);
    m.r[3] = XMVectorSetW(pos, 1.0f);
    return m;
}

float Smooth(float current, float target, float dt, float tau)
{
    return current + (target - current) * (1.0f - std::exp(-dt / tau));
}

float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Sign(float v) { return v > 0.0f ? 1.0f : (v < 0.0f ? -1.0f : 0.0f); }

constexpr uint32_t kMaxCars = 10;
constexpr float kStep = 1.0f / 120.0f;  // simulation step (s)
constexpr int kLaps = 3;
constexpr float kPivotHeight = 0.55f;   // body roll / pitch pivot above the road (m)
constexpr uint32_t kPatternGlassBit = 0x8000u; // glass faces (material type 160, tools/export_track.py)
// Speedometer as the game's: km/h = speed * 340 / 21000 in game units, 256 units = 1 m.
constexpr float kKmhPerMs = 256.0f * 340.0f / 21000.0f;
} // namespace

// Terrain blend (tools/terrain_blend.py): the BLND layers become descriptors after the HD
// rectangles (Scene.hlsl FetchBlend); without an HD pack the table holds the descriptors alone.
// Blended faces whose layer does not fit keep bit 31 but find no descriptor: drawn unblended.
void ScreamerScene::SetupTerrainBlend(const uint8_t* chunks, size_t size)
{
    blendLayers_.clear();
    std::vector<BlendLayer> layers;
    if (!FindBlendChunk(chunks, size, layers) || layers.empty()) return;
    size_t blended = 0;
    for (const Vertex& v : vertices_) blended += HasTerrainBlend(v.pattern);
    const uint32_t materials = hd_.rgba.empty() ? 0u : static_cast<uint32_t>(hd_.rects.size() / 4);
    if (hd_.rgba.empty()) hd_.rects.clear();
    hd_.materials = materials;
    const uint32_t written = WriteBlendDescriptors(hd_.rects, materials, layers, hdIndex_, 0u, surfaces_.game == 2);
    if (written < layers.size())
        LogWarn("Terrain blend: %u of %zu layers fit after %u HD materials (the others draw unblended)", written,
                layers.size(), materials);
    blendLayers_ = std::move(layers);
    LogInfo("Terrain blend: %zu layers, %zu blended vertices%s", blendLayers_.size(), blended,
            materials ? "" : " (no HD pack: original textures)");
}

// HD texture pack next to the track (tools/hd_textures.py): <track>_hd.bin + <track>_hd.png.
// Tags every textured vertex with its HD material (pattern bits 16..31 = index + 1).
void ScreamerScene::LoadHdPack(const std::wstring& scrmPath)
{
    const auto name = S1TrackArtStem(scrmPath);
    const auto stem = (std::filesystem::path(scrmPath).parent_path() / (name + L"_hd")).wstring();
    std::ifstream f(stem + L".bin", std::ios::binary);
    if (!f) return;
    std::vector<uint8_t> data((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    Reader r{data};
    char magic[4];
    r.Bytes(magic, 4);
    const uint32_t version = r.U32(), scale = r.U32(), w = r.U32(), h = r.U32(), count = r.U32();
    // v2 adds a per-material info word (class, alpha meaning; see tools/hd_textures.py).
    if (!r.ok || std::memcmp(magic, "SCHD", 4) != 0 || (version != 1 && version != 2) || count == 0 ||
        count > kHdMaterialMask)
    {
        LogWarn("HD pack %s_hd.bin: unsupported", WideToUtf8(stem).c_str());
        return;
    }
    std::unordered_map<uint64_t, uint32_t> index;
    std::vector<uint32_t> rects, infos;
    for (uint32_t i = 0; i < count && r.ok; ++i)
    {
        const uint32_t base = r.U32(), size = r.U32();
        index.emplace((uint64_t(base) << 32) | size, i); // the first entry (frame sequences repeat keys)
        for (int k = 0; k < 4; ++k) rects.push_back(r.U32());
        const uint32_t info = version >= 2 ? r.U32() : 0u;
        infos.push_back(info);
        rects.back() |= (info & 0xFFu) << HdTexturePack::kClassShift;
    }
    if (!r.ok) return;
    HdTexturePack pack;
    if (!ReadImageRgba(stem + L".png", pack.rgba, pack.width, pack.height) || pack.width != w || pack.height != h)
    {
        LogWarn("HD pack %s_hd.png missing or wrong size", WideToUtf8(stem).c_str());
        return;
    }
    pack.rects = std::move(rects);
    size_t tagged = 0, animHd = 0, animOriginal = 0;
    for (Vertex& v : vertices_)
    {
        const uint32_t pattern = v.pattern & 0xFFu;
        if (!IsAtlasPattern(pattern)) continue; // waterfalls: their rock texels too
        auto it = index.find((uint64_t(v.texBase) << 32) | v.texSize);
        if (it == index.end()) continue;
        // An animated texture keeps its HD rectangle only when the pack has all its frames after it
        // (the shader adds the frame); else it runs on the original texels.
        if (IsFlipbookVertex(v))
        {
            const uint32_t frames = ((v.color >> 16) & 255u) + 1u;
            if (!(infos[it->second] & kHdInfoFrames) || ((infos[it->second] >> 16) & 255u) + 1u != frames ||
                frames > count - it->second)
            {
                ++animOriginal;
                continue;
            }
            ++animHd;
        }
        v.pattern = (v.pattern & ~(kHdMaterialMask << 16)) | ((it->second + 1) << 16);
        ++tagged;
    }
    hdIndex_.clear();
    for (const auto& kv : index) hdIndex_[kv.first] = kv.second + 1;
    pack.materials = count;
    hd_ = std::move(pack);
    LogInfo("HD textures: %u materials x%u, atlas %ux%u, %zu vertices (animated textures: %zu with their HD "
            "frames, %zu on the original texels: the pack has no frames for them)",
            count, scale, w, h, tagged, animHd, animOriginal);
}

bool ScreamerScene::LoadSkyHd(const std::wstring& path)
{
    skyHd_.clear();
    skyHdW_ = skyHdH_ = 0;
    std::vector<uint8_t> rgba;
    UINT w = 0, h = 0;
    if (path.empty() || !ReadImageRgba(path, rgba, w, h)) return false;
    // The original panorama is 2:1. The extended version adds half that height above it
    // for the cap up to the zenith. The shader uses the same aspect test.
    if (w < 512 || w > 8192 || (w != 2 * h && 3 * w != 4 * h))
    {
        LogWarn("HD sky %s: %ux%u, expected a 2:1 panorama or 4:3 extended sky", WideToUtf8(path).c_str(), w, h);
        return false;
    }
    mountain::SetCoverage(rgba, int(w), int(h));
    skyHd_ = std::move(rgba);
    skyHdW_ = w;
    skyHdH_ = h;
    LogInfo("HD sky: %ux%u (%s)", w, h, WideToUtf8(path).c_str());
    return true;
}

// Car bodies are low-poly and flat-faced: vertex normals are smoothed across gentle edges so
// ray-traced clear-coat reflections flow over the body instead of mirroring every facet; creases
// (> ~35 degrees) stay sharp. The original look draws textures unlit, so only reflections and the
// sun-facing term of the RT shadows see the change. Both ranges share one neighbourhood (the lit
// lamps are copies of body faces).
void ScreamerScene::SmoothNormals(const MeshRange& a, const MeshRange& b)
{
    SmoothCarNormals(vertices_, indices_, a, b); // src/S1RaceCars.cpp (the menu's car screen smooths the same way)
}

// Optional SMOT and SPOS sidecars share the SCRM texels. Append their triangles
// outside the track range so they cannot become road or walls.
bool ScreamerScene::LoadScenery(const std::wstring& scrmPath)
{
    std::filesystem::path stem(scrmPath);
    stem.replace_extension();
    const std::wstring motion = stem.wstring() + L"_motion.bin", poses = stem.wstring() + L"_poses.bin";
    std::error_code motionError, poseError;
    const bool paths = std::filesystem::exists(motion, motionError);
    const bool assemblies = std::filesystem::exists(poses, poseError);
    if (motionError || poseError)
    {
        LogError("Cannot check for scenery next to %s", WideToUtf8(scrmPath).c_str());
        return false;
    }
    if (!paths && !assemblies) return true; // legacy track
    std::string track = WideToUtf8(stem.filename().wstring());
    for (char& ch : track) ch = char(std::toupper(static_cast<unsigned char>(ch)));
    S1Scenery data;
    std::string error;
    if (paths && !LoadS1Scenery(motion, track, atlasW_, atlasH_, data, error))
    {
        LogError("%s: %s", WideToUtf8(motion).c_str(), error.c_str());
        return false;
    }
    if (assemblies && !LoadS1Poses(poses, track, track_.indexCount, sceneryPoses_, error))
    {
        LogError("%s: %s", WideToUtf8(poses).c_str(), error.c_str());
        return false;
    }
    size_t copies = 0;
    for (const auto& block : sceneryPoses_) copies += block.indexCount;
    if (size_t(track_.indexStart) + track_.indexCount > indices_.size() ||
        vertices_.size() + data.vertices.size() + copies > UINT32_MAX ||
        indices_.size() + data.indices.size() + copies > UINT32_MAX)
    {
        LogError("Track and scenery exceed the mesh index range");
        return false;
    }
    const uint32_t firstVertex = uint32_t(vertices_.size()), firstIndex = uint32_t(indices_.size());
    vertices_.insert(vertices_.end(), data.vertices.begin(), data.vertices.end());
    for (uint32_t index : data.indices) indices_.push_back(firstVertex + index);
    for (auto& object : data.objects) object.indexStart += firstIndex;
    scenery_ = std::move(data.objects);
    sceneryTrackStart_ = track_.indexStart;
    const uint32_t rows = paths ? uint32_t(data.extraRows.size() / (atlasW_ * 4)) : 0;
    if (rows)
    {
        // The SMOT loader validated each face against its own row. The same
        // frame-zero key may already be in the track's material table.
        atlas_.insert(atlas_.end(), data.extraRows.begin(), data.extraRows.end());
        atlasH_ += rows;
        flipbooks_ = FindFlipbooks(atlas_, atlasW_, atlasH_);
    }
    LogInfo("S1 scenery: %s, %zu objects, %zu triangles, %u frame tables",
            track.c_str(), scenery_.size(), data.indices.size() / 3, rows);

    // Keep the original material, UVs and vertex order. The world-to-local
    // transform swaps two axes, reversing the sign of the geometric normals.
    // Degenerate the original triangles in place, preserving surface indices.
    for (auto& block : sceneryPoses_)
    {
        const XMMATRIX local = XMLoadFloat4x3(&block.toLocal);
        const uint32_t start = track_.indexStart + block.indexStart;
        block.indexStart = uint32_t(indices_.size());
        for (uint32_t t = start; t < start + block.indexCount; t += 3)
        {
            for (uint32_t j = 0; j < 3; ++j)
            {
                Vertex v = vertices_[indices_[t + j]];
                XMStoreFloat3(&v.pos, XMVector3TransformCoord(XMLoadFloat3(&v.pos), local));
                const XMVECTOR normal = XMVector3TransformNormal(XMLoadFloat3(&v.normal), local);
                XMStoreFloat3(&v.normal, XMVectorNegate(XMVector3Normalize(normal)));
                indices_.push_back(uint32_t(vertices_.size()));
                vertices_.push_back(v);
            }
            indices_[t + 1] = indices_[t + 2] = indices_[t];
        }
    }
    if (assemblies)
        LogInfo("S1 poses: %s, %zu blocks, %zu triangles", track.c_str(), sceneryPoses_.size(), copies / 3);
    return true;
}

bool ScreamerScene::Load(const std::wstring& path, const std::wstring& propFile)
{
    std::ifstream f(path, std::ios::binary);
    if (!f)
    {
        LogError("Cannot open %s", WideToUtf8(path).c_str());
        return false;
    }
    // Read the track in one operation. Walking the stream a byte at a
    // time delayed every transition into a session.
    f.seekg(0, std::ios::end);
    const std::streamoff bytes = f.tellg();
    if (bytes <= 0) return false;
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> data(static_cast<size_t>(bytes));
    if (!f.read(reinterpret_cast<char*>(data.data()), bytes))
    {
        LogError("Cannot read %s", WideToUtf8(path).c_str());
        return false;
    }
    Reader r{data};

    char magic[4];
    r.Bytes(magic, 4);
    const uint32_t version = r.U32();
    if (!r.ok || std::memcmp(magic, "SCRM", 4) != 0 || (version != 4 && version != 5))
    {
        LogError("%s is not a .scrm v4 file (re-run tools/export_track.py)", WideToUtf8(path).c_str());
        return false;
    }
    const uint32_t vertexCount = r.U32();
    const uint32_t indexCount = r.U32();
    const uint32_t partCount = r.U32();
    atlasW_ = r.U32();
    atlasH_ = r.U32();
    const uint32_t pathCount = r.U32();
    skyRow_ = r.U32();
    // One read per statement: argument evaluation order is unspecified in C++.
    fog_.x = r.F32();
    fog_.y = r.F32();
    fog_.z = r.F32();
    skyTop_.x = r.F32();
    skyTop_.y = r.F32();
    skyTop_.z = r.F32();

    // The local wheelhouse repair reserves kind 6 for the indexed positions
    // of the previous collision shell. Revisions 7 and 8 share those contacts.
    // A replacement body can keep the original suspension and footprint
    // rules. Match its contact part separately from reconstructed bodies.
    constexpr float kLegacyContactsRevision = -9.0f;
    constexpr float kLegacyMirrorsRevision = -10.0f;
    float expectedContacts[16] = {};
    uint64_t partEnd = 0;
    obstaclePreview_ = {};
    for (uint32_t i = 0; i < partCount && r.ok; ++i)
    {
        char name[32];
        r.Bytes(name, 32);
        MeshRange range;
        range.indexStart = r.U32();
        range.indexCount = r.U32();
        const uint32_t kind = r.U32();
        const uint32_t owner = r.U32();
        XMFLOAT3 offset;
        offset.x = r.F32();
        offset.y = r.F32();
        offset.z = r.F32();
        const float radius = r.F32();
        // A private placement preview appends one draw after all existing parts.
        // Never feed its triangles to track collision, vegetation or a car model.
        if (kind == 7)
        {
            if (owner != UINT32_MAX || version != 5 || i + 1 != partCount || !track_.indexCount ||
                range.indexStart < partEnd || range.indexStart % 3 || !range.indexCount || range.indexCount % 3 ||
                uint64_t(range.indexStart) + range.indexCount != indexCount)
            {
                LogError("Invalid S2 obstacle preview range");
                return false;
            }
            obstaclePreview_ = range;
            sceneryTrackStart_ = track_.indexStart;
            continue;
        }
        partEnd = std::max(partEnd, uint64_t(range.indexStart) + range.indexCount);
        if (kind == 0)
        {
            track_ = range;
            continue;
        }
        if (owner >= 16) continue;
        if (kind == 6)
        {
            if (expectedContacts[owner] == 0.0f) return false;
            const MeshRange body = models_[owner].body;
            const bool legacyContacts = radius == kLegacyContactsRevision;
            if (radius != expectedContacts[owner] || !range.indexCount ||
                (legacyContacts && (offset.x != 0.0f || offset.y != 0.0f || offset.z != 0.0f ||
                                    uint64_t(range.indexStart) + range.indexCount > body.indexStart)) ||
                range.indexCount % 3 || range.indexStart % 3 ||
                range.indexStart > indexCount || range.indexCount > indexCount - range.indexStart ||
                (range.indexStart < uint64_t(body.indexStart) + body.indexCount &&
                 range.indexStart + range.indexCount > body.indexStart))
            {
                LogError("Invalid car contact shell for model %u", owner);
                return false;
            }
            models_[owner].contactShell = range;
            expectedContacts[owner] = 0.0f;
            continue;
        }
        if (models_.size() <= owner) models_.resize(owner + 1);
        if (kind == 1)
        {
            if (expectedContacts[owner] != 0.0f || models_[owner].contactShell.indexCount) return false;
            const bool legacyContacts = radius == kLegacyContactsRevision || radius == kLegacyMirrorsRevision;
            if (legacyContacts) expectedContacts[owner] = kLegacyContactsRevision;
            else if (radius == -7.0f || radius == -8.0f) expectedContacts[owner] = -7.0f;
            else if (radius == -11.0f || radius == -12.0f) expectedContacts[owner] = -11.0f;
            else if (radius == -13.0f || radius == -14.0f) expectedContacts[owner] = -13.0f;
            else if (radius == -15.0f || radius == -16.0f) expectedContacts[owner] = -15.0f;
            models_[owner].body = range;
            // Keep the seat with the original body through grid swaps and repeated rivals.
            if (owner == s1car::kSpecialModel) models_[owner].seat = CabinSeat::Centre;
            models_[owner].reconstructed = !legacyContacts && radius <= -2.0f;
            models_[owner].flushFront = wheelArch::FlushFront(owner, radius);
            models_[owner].finishCandidate = carFinish::SupportedShell(owner, radius);
        }
        else if (kind == 4 || kind == 5)
        {
            models_[owner].lamps = range;
            models_[owner].lampKind = kind;
        }
        else if (kind == 2 || kind == 3)
        {
            Wheel w;
            w.mesh = range;
            w.offset = offset;
            w.radius = radius > 0.05f ? radius : 0.4f;
            w.front = offset.z < 0.0f; // car models face -Z
            w.spins = kind == 3;
            models_[owner].wheels.push_back(w);
        }
    }

    for (float missing : expectedContacts)
    {
        if (missing == 0.0f) continue;
        LogError("Missing car contact shell");
        return false;
    }

    vertices_.resize(vertexCount);
    r.Bytes(vertices_.data(), size_t(vertexCount) * sizeof(Vertex));
    indices_.resize(indexCount);
    r.Bytes(indices_.data(), size_t(indexCount) * 4);
    atlas_.resize(size_t(atlasW_) * atlasH_ * 4);
    r.Bytes(atlas_.data(), atlas_.size());
    // Check the original indices before copying triangles into separate scenery draws.
    for (uint32_t idx : indices_)
    {
        if (idx >= vertexCount)
        {
            LogError("%s: index out of range", WideToUtf8(path).c_str());
            return false;
        }
    }
    // Animated textures (tools/flipbook.py): their frame tables; --original-anim turns the
    // waterfall sheets back into the original's faces running the flipbook.
    flipbooks_ = FindFlipbooks(atlas_, atlasW_, atlasH_);
    if (originalAnim_)
    {
        const size_t n = RestoreOriginalAnimation(vertices_, flipbooks_);
        if (n) LogInfo("Original animation: %zu waterfall vertices back to the original's flipbook", n);
    }
    for (const Vertex& vertex : vertices_)
    {
        if (!IsFlipbookVertex(vertex)) continue;
        const auto table = flipbooks_.find(FlipbookKey(vertex.texBase, vertex.texSize));
        if (table == flipbooks_.end() || vertex.color != FlipbookColour(table->second))
        {
            LogError("Animated vertex references an invalid frame table");
            return false;
        }
    }
    // Check against the original SCRM dimensions before animated scenery extends the atlas.
    const UINT trackHeight = trackAtlasH_ = atlasH_;
    if (r.ok && !LoadScenery(path)) return false;
    if (!flipbooks_.empty())
    {
        size_t fv = 0;
        for (const Vertex& v : vertices_) fv += IsFlipbookVertex(v) ? 1 : 0;
        LogInfo("Flipbooks: %zu animated textures, %zu vertices", flipbooks_.size(), fv);
    }
    LoadHdPack(path);
    courseProps_ = {};
    propLayout_ = 0;
    if (!propFile.empty())
    {
        std::string id = WideToUtf8(std::filesystem::path(path).stem().wstring()), error;
        for (char& ch : id) ch = char(std::toupper(static_cast<unsigned char>(ch)));
        if (!LoadS1Props(propFile, id, atlasW_, trackHeight, courseProps_, error) ||
            !AttachS1PropHd(courseProps_, hd_, error))
        {
            LogError("[race] %s", error.c_str());
            return false;
        }
    }
    for (uint32_t i = 0; i < pathCount && r.ok; ++i)
    {
        Path p;
        const uint32_t n = r.U32();
        if (n < 4 || n > 1000000)
        {
            r.ok = false;
            break;
        }
        p.points.resize(n);
        p.bank.assign(n, 0.0f);
        if (version >= 5)
        {
            for (uint32_t k = 0; k < n; ++k)
            {
                p.points[k].x = r.F32();
                p.points[k].y = r.F32();
                p.points[k].z = r.F32();
                p.bank[k] = r.F32();
            }
        }
        else
        {
            r.Bytes(p.points.data(), size_t(n) * sizeof(XMFLOAT3));
        }
        p.dist.assign(n + 1, 0.0f);
        for (uint32_t k = 1; k <= n; ++k)
        {
            XMVECTOR a = XMLoadFloat3(&p.points[k - 1]);
            XMVECTOR b = XMLoadFloat3(&p.points[k % n]);
            p.dist[k] = p.dist[k - 1] + XMVectorGetX(XMVector3Length(b - a));
        }
        p.length = p.dist.back();
        paths_.push_back(std::move(p));
    }

    // Optional trailing chunks: realistic vegetation (VEG1, src/ScreamerVegetation.cpp), then
    // road surfaces (SURF, src/Surfaces.h). Unknown chunks end the walk (newer exporters).
    for (size_t p = r.p; r.ok && p + 8 <= data.size();)
    {
        const uint8_t* chunk = data.data() + p;
        size_t used = 0;
        if (std::memcmp(chunk, "VEG1", 4) == 0)
            LoadVegetation(chunk, data.size() - p, used);
        else if (std::memcmp(chunk, "SURF", 4) == 0)
            LoadSurfaces(chunk, data.size() - p, used);
        else if (std::memcmp(chunk, "BLND", 4) == 0)
            used = TrailingChunkSize(chunk, data.size() - p);
        else if (std::memcmp(chunk, "SLOD", 4) == 0)
        {
            used = lowLayout_.Read(chunk, data.size() - p, track_.indexCount, vegetation_.instances.size());
            if (!used) LogWarn("SLOD chunk invalid. Keeping the full static layout.");
        }
        if (used == 0 || used > data.size() - p) break;
        p += used;
    }
    if (r.ok && r.p < data.size()) SetupTerrainBlend(data.data() + r.p, data.size() - r.p);

    if (!r.ok || paths_.empty() || models_.empty())
    {
        LogError("%s is truncated, or has no racing line / car model", WideToUtf8(path).c_str());
        return false;
    }
    if (obstaclePreview_.indexCount)
    {
        if (surfaces_.game != 2)
        {
            LogError("Obstacle preview requires an S2 track");
            return false;
        }
        LogInfo("S2 obstacle preview: %u visual triangles, no contact response", obstaclePreview_.indexCount / 3);
    }
    LoadFixtureLights(path);
    for (const CarModel& m : models_) SmoothNormals(m.body, m.lamps);
    for (CarModel& m : models_)
    {
        MeasureTreads(m);
        float zf = 0.0f, zr = 0.0f;
        for (const Wheel& w : m.wheels)
        {
            if (w.front) zf = std::min(zf, w.offset.z);
            else zr = std::max(zr, w.offset.z);
        }
        if (zr - zf > 1.0f) m.wheelbase = zr - zf;
        // Cabin under the glass canopy (glass look): beltline = lowest glass vertex, roof =
        // highest, seat backs just behind the highest point of the canopy, half width = widest
        // glass near the beltline.
        float belt = 1e9f, roof = -1e9f, roofZ = 0.0f, halfWidth = 0.0f;
        for (uint32_t k = m.body.indexStart; k < m.body.indexStart + m.body.indexCount; ++k)
        {
            const Vertex& v = vertices_[indices_[k]];
            if ((v.pattern & kPatternGlassBit) == 0) continue;
            belt = std::min(belt, v.pos.y);
            if (v.pos.y > roof) { roof = v.pos.y; roofZ = v.pos.z; }
        }
        for (uint32_t k = m.body.indexStart; k < m.body.indexStart + m.body.indexCount; ++k)
        {
            const Vertex& v = vertices_[indices_[k]];
            if ((v.pattern & kPatternGlassBit) != 0 && v.pos.y < belt + 0.15f)
                halfWidth = std::max(halfWidth, std::fabs(v.pos.x));
        }
        if (roof > belt) m.cabin = XMFLOAT4(belt, roof, roofZ + 0.25f, std::max(halfWidth, 0.5f));
        // Glass faces to the end of the body range: their own draw (blended over the cockpit
        // when it is shown, the opaque glass look with the shader cabin otherwise).
        std::vector<uint32_t> opaque, glass;
        for (uint32_t k = m.body.indexStart; k + 3 <= m.body.indexStart + m.body.indexCount; k += 3)
        {
            std::vector<uint32_t>& dst = (vertices_[indices_[k]].pattern & kPatternGlassBit) ? glass : opaque;
            dst.insert(dst.end(), indices_.begin() + k, indices_.begin() + k + 3);
        }
        std::copy(opaque.begin(), opaque.end(), indices_.begin() + m.body.indexStart);
        std::copy(glass.begin(), glass.end(), indices_.begin() + m.body.indexStart + opaque.size());
        m.glass.indexStart = m.body.indexStart + static_cast<uint32_t>(opaque.size());
        m.glass.indexCount = static_cast<uint32_t>(glass.size());
        m.body.indexCount = static_cast<uint32_t>(opaque.size());
    }
    for (size_t k = 0; k < models_.size(); ++k)
    {
        // Lamps (lighting / weather): one line per model, model coordinates (nose = -Z).
        FindLamps(models_[k]);
        const CarModel& m = models_[k];
        std::string text;
        char item[96];
        for (const LampSpot& s : m.heads)
        {
            std::snprintf(item, sizeof(item), " head (%.2f %.2f %.2f r %.2f)", s.pos.x, s.pos.y, s.pos.z, s.size);
            text += item;
        }
        for (const LampSpot& s : m.rears)
        {
            std::snprintf(item, sizeof(item), " %s (%.2f %.2f %.2f r %.2f)", m.lampKind == 5 ? "exhaust" : "brake",
                          s.pos.x, s.pos.y, s.pos.z, s.size);
            text += item;
        }
        LogInfo("Car model %zu lamps:%s", k, text.empty() ? " none" : text.c_str());
    }

    size_t cars = std::min<size_t>(paths_.size(), kMaxCars);
    if (maxCars_ > 0 && maxCars_ < cars) cars = maxCars_; // --opponents (front end)
    cars_.resize(cars);
    carPositions_.resize(cars);
    for (size_t k = 0; k < cars; ++k)
    {
        cars_[k].topSpeed = 60.0f + 1.4f * float((k * 7) % 5) - 0.5f * float(k);
        cars_[k].grip = 20.0f + 1.5f * float((k * 3) % 4);
    }
    telemetry_.cars = static_cast<int>(cars);
    telemetry_.laps = kLaps;
    s2trees::Report trees{};
    if (surfaces_.game == 2)
        trees = s2trees::Convert(vegetation_,vertices_,indices_,track_,atlas_,atlasW_,atlasH_);
    BuildCollision();
    const Path& line = paths_.front();
    if (surfaces_.game == 2 && !vegetation_.Empty())
    {
        const auto moved = s2trees::ClearRoad(vegetation_,vertices_,indices_,line.points,world_,track_,trees.planted);
        LogInfo("S2 trees: %zu crosses, %zu panels, %zu solids, %zu new plants, %zu triangles retired, %zu moved",
                trees.crossed,trees.panels,trees.solids,trees.planted,trees.retired,moved);
    }
    tunnels_.Build(line.length, [&](float s) { return SamplePath(line, s).pos; },
                   [&](const XMFLOAT3& p) { return world_.CoveredRoad(p); });

    LogInfo("Screamer track: %u vertices, %u triangles, %zu car models, %zu racing lines (%.0f m), atlas %ux%u",
            vertexCount, indexCount / 3, models_.size(), paths_.size(), paths_[0].length, atlasW_, atlasH_);
    return true;
}

void ScreamerScene::LoadSurfaces(const uint8_t* data, size_t size, size_t& used)
{
    SurfaceData s;
    if (!ParseSurfaceChunk(data, size, s, used))
    {
        LogWarn("SURF chunk unreadable: no road surfaces");
        used = 0;
        return;
    }
    // Per-face ids only for the track part they were written for (a tool may have changed it).
    s.perFace = s.trackStart == track_.indexStart && size_t(s.trackTriangles) * 3 == track_.indexCount;
    surfaces_ = std::move(s);
    LogSurfaceTable(surfaces_);
}

void ScreamerScene::SetCarLine(size_t car, const std::vector<XMFLOAT3>& points, const std::vector<float>& bank,
                               float shift)
{
    if (car >= cars_.size() || points.size() < 4) return;
    Path p;
    p.points = points;
    p.bank = bank;
    p.bank.resize(points.size(), 0.0f);
    const size_t n = points.size();
    p.dist.assign(n + 1, 0.0f);
    for (size_t k = 1; k <= n; ++k)
        p.dist[k] = p.dist[k - 1] + XMVectorGetX(XMVector3Length(XMLoadFloat3(&points[k % n]) - XMLoadFloat3(&points[k - 1])));
    p.length = p.dist.back();
    // The AI's room to the walls along the new line (feat/physics): where the collision world
    // has walls (the first leg's), the drivers keep off them as on a track.
    if (!world_.Empty())
        MeasureRoom(world_, p, physicsLegacy_ ? 1.4f : std::max(1.4f, models_[car % models_.size()].roof + 0.05f), 0.0f);
    paths_[car] = std::move(p);
    if (pathVersions_.size() != paths_.size()) pathVersions_.resize(paths_.size(), 0);
    ++pathVersions_[car];
    cars_[car].s -= shift;
}

bool ScreamerScene::PutModelFirst(size_t m)
{
    return PutModelAt(0, m);
}

bool ScreamerScene::PutModelAt(size_t i, size_t m)
{
    if (m == i) return true;
    if (m >= models_.size() || i >= models_.size() || !draws_.empty())
    {
        LogWarn("--player-car %zu: %s", m, m >= models_.size() || i >= models_.size() ? "no such car model in this track" : "too late (draws built)");
        return false;
    }
    if (modelOrder_.empty())
        for (size_t k = 0; k < models_.size(); ++k) modelOrder_.push_back(k);
    std::swap(models_[i], models_[m]);
    std::swap(modelOrder_[i], modelOrder_[m]);
    RefreshCarContacts(i, m);
    if (i == 0) LogInfo("Front end: car slot 0 drives car model %zu (models 0 and %zu swapped)", m, m);
    else LogInfo("Front end: car model %zu takes place %zu of the model list (models %zu and %zu swapped)", m, i, i, m);
    return true;
}

bool ScreamerScene::TryS1RivalGrid(size_t playerSlot, size_t playerModel, char difficulty, bool manual)
{
    const auto order = s1car::RivalGrid(cars_.size(), playerSlot, playerModel, difficulty, manual);
    if (order.empty() || !draws_.empty() || !modelOrder_.empty()) return false;
    for (const auto& entry : order)
        if (entry.model >= models_.size() || !models_[entry.model].body.indexCount) return false;

    std::vector<CarModel> grid;
    grid.reserve(order.size());
    for (const auto& entry : order)
    {
        grid.push_back(models_[entry.model]);
        grid.back().alternate = entry.alternate;
        modelOrder_.push_back(entry.model);
    }
    models_ = std::move(grid);
    RefreshCarContacts();
    LogInfo("[s1] grid %c: %zu rivals, player slot %zu drives model %zu", difficulty, cars_.size() - 1, playerSlot, playerModel);
    return true;
}

bool ScreamerScene::SetS1Pace(const ClassicDriveData& data, size_t difficulty, size_t playerSlot, bool overdrive)
{
    if (!rivalPace_.Configure(data, difficulty, cars_.size(), playerSlot, overdrive)) return false;
    if (cars_[playerSlot].external)
    {
        rivalPlayer_ = playerSlot;
        gridStagger_.resize(cars_.size());
        for (size_t k = 0; k < cars_.size(); ++k)
        {
            const XMVECTOR delta = XMLoadFloat3(&paths_[playerSlot].points.front()) - XMLoadFloat3(&paths_[k].points.front());
            const auto start = SamplePath(paths_[k], 0);
            gridStagger_[k] = XMVectorGetX(XMVector3Dot(delta, XMLoadFloat3(&start.fwdFlat)));
        }
    }
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        if (cars_[k].external) continue;
        cars_[k].topSpeed = rivalPace_.At(k)->maxSpeed;
        const auto& path = paths_[k];
        std::vector<XMFLOAT3> line;
        if (S1KeepLineOnRoad(data.area, models_[k % models_.size()].halfW, path.points, path.dist, line))
        {
            SetCarLine(k, line, path.bank, 0.0f);
            LogInfo("[s1] adjusted an off-road section on racing line %zu", k);
        }
    }
    LogInfo("[s1] individual pace for %zu opponents, %zu lap markers", cars_.size() - 1, data.zones.size());
    return true;
}

void ScreamerScene::RefreshCarContacts(size_t swappedA, size_t swappedB)
{
    // Tyre contacts and wall clearance follow the selected models.
    BuildSuspension();
    susp_.clear();
    leanScale_.clear();
    bodyBounds_.clear();
    if (!world_.Empty())
        for (size_t k = 0; k < paths_.size(); ++k)
            if (swappedA == SIZE_MAX || k % models_.size() == swappedA || k % models_.size() == swappedB)
                MeasureRoom(world_, paths_[k], physicsLegacy_ ? 1.4f : std::max(1.4f, models_[k % models_.size()].roof + 0.05f), 0.0f);
}

size_t ScreamerScene::OriginalModel(size_t car) const
{
    const size_t m = models_.empty() ? 0 : car % models_.size();
    return m < modelOrder_.size() ? modelOrder_[m] : m;
}

int ScreamerScene::CockpitMirrors(MirrorTargets* targets) const
{
    if (targets) *targets = {};
    if (!HasDashboard()) return 0;
    const size_t follow = std::min(followCar_, carDrawStart_.size() - 1);
    return FittedMirrors(*cockpits_.Model(OriginalModel(follow)), models_[follow % models_.size()].body,
                         vertices_, indices_, targets);
}

MirrorInset ScreamerScene::PreviewMirror(const MirrorTarget& target, float aspect) const
{
    if (!HasDashboard() || followCar_ >= carDrawStart_.size()) return {};
    const auto& body = draws_[carDrawStart_[followCar_]];
    return MakeMirrorInset(camera_, body.world, target, aspect);
}

bool ScreamerScene::HasDashboard() const
{
    return !models_.empty() && !carDrawStart_.empty() &&
           cockpits_.Model(OriginalModel(std::min(followCar_, carDrawStart_.size() - 1))) != nullptr;
}

// Apply the selected paint before the damage stage builds its per-model meshes.
// A grid already has one descriptor per slot. Expand a shorter model list
// before painting a manual player without changing the model IDs in recordings.
bool ScreamerScene::SelectGridPaint(const std::wstring& track, size_t manualPlayer)
{
    const bool manual = manualPlayer != SIZE_MAX;
    if (!manual && std::none_of(models_.begin(), models_.end(), [](const CarModel& m) { return m.alternate; }))
        return true;
    if (!draws_.empty() || (manual && manualPlayer >= cars_.size()) || models_.empty() || manualSlot_ != SIZE_MAX)
        return false;
    S1Paint paint;
    if (!paint.Load(track) || !paint.Matches(atlasW_, trackAtlasH_)) return !manual;
    bool matchingCabins = paint.cockpitVertices == cockpitVertices_;
    if (matchingCabins)
        for (const auto& change : paint.colours)
            if (vertices_[cockpitStart_ + change.index].color != change.original) { matchingCabins = false; break; }
    if (manual)
    {
        const size_t owner = OriginalModel(manualPlayer);
        if (!matchingCabins || !paint.HasCockpit(owner) || !cockpits_.Model(owner) ||
            !paint.HasExterior(models_[manualPlayer % models_.size()].body, vertices_, indices_)) return false;
    }
    if (manual && cars_.size() > models_.size())
    {
        const size_t count = models_.size();
        if (modelOrder_.empty())
            for (size_t i = 0; i < count; ++i) modelOrder_.push_back(i);
        models_.reserve(cars_.size());
        modelOrder_.reserve(cars_.size());
        for (size_t i = count; i < cars_.size(); ++i)
        {
            models_.push_back(models_[i % count]);
            modelOrder_.push_back(modelOrder_[i % count]);
        }
    }
    if (manual)
    {
        manualSlot_ = manualPlayer;
        stockBody_ = models_[manualPlayer].body;
        models_[manualPlayer].alternate = true;
    }
    for (size_t i = 0; i < models_.size(); ++i)
    {
        auto& m = models_[i];
        if (!m.alternate) continue;
        m.body = paint.Copy(m.body, vertices_, indices_, &hdIndex_);
        m.glass = paint.Copy(m.glass, vertices_, indices_, &hdIndex_);
        m.lamps = paint.Copy(m.lamps, vertices_, indices_, &hdIndex_);
        // The same model may appear in several grid slots. Its cockpit
        // geometry and colour delta only need applying once.
        const size_t owner = OriginalModel(i);
        if (!matchingCabins || !paint.HasCockpit(owner)) continue;
        const auto* interior = cockpits_.Model(owner);
        if (!interior) continue;
        auto inserted = manualInteriors_.try_emplace(owner, *interior);
        if (inserted.second)
            for (auto& part : inserted.first->second.parts)
                part.mesh = paint.Copy(part.mesh, vertices_, indices_, nullptr, cockpitStart_);
    }
    return true;
}

bool ScreamerScene::SelectGhostPaint(const std::wstring& track, size_t model, bool manual)
{
    if (model >= models_.size() || !draws_.empty()) return false;
    if (model == manualSlot_)
    {
        if (!manual) ghostBody_ = stockBody_;
    }
    else if (manual)
    {
        S1Paint paint;
        // The ghost uses the exterior only. Its source keys can belong to a
        // different car from the cockpit recorded in the same paint table.
        if (!paint.Load(track) || !paint.Matches(atlasW_, trackAtlasH_) ||
            !paint.HasExterior(models_[model].body, vertices_, indices_))
            return false;
        ghostBody_ = paint.Copy(models_[model].body, vertices_, indices_, &hdIndex_);
    }
    return true;
}

void ScreamerScene::CarPoseDraws(size_t car, std::vector<size_t>& out) const
{
    out.clear();
    if (car >= carDrawStart_.size() || car >= glassDraw_.size()) return;
    const CarModel& m = models_[car % models_.size()];
    for (size_t i = 0; i <= m.wheels.size(); ++i) out.push_back(carDrawStart_[car] + i); // body, wheels
    out.push_back(glassDraw_[car]);
}

void ScreamerScene::PlaceGhost(const std::vector<XMFLOAT4X4>* worlds, bool cut)
{
    if (!ghostDrawCount_ || ghostDrawStart_ >= draws_.size() || ghostDrawCount_ > draws_.size() - ghostDrawStart_) return;
    const CarModel* model = ghostModel_ >= 0 && size_t(ghostModel_) < models_.size() ? &models_[size_t(ghostModel_)] : nullptr;
    // The part list is body, wheels, glass. A previous ghost may have reserved
    // extra draws, so a valid pose must match the active model's range.
    const bool complete = model && ghostDrawCount_ == model->wheels.size() + 2 && worlds && worlds->size() == ghostDrawCount_;
    const bool reset = cut || (draws_[ghostDrawStart_].flags & kDrawHidden) != 0;
    for (size_t i = 0; i < ghostDrawCount_; ++i)
    {
        DrawItem& d = draws_[ghostDrawStart_ + i];
        const bool wasHidden = (d.flags & kDrawHidden) != 0;
        if (!complete)
        {
            d.flags |= kDrawHidden;
            continue;
        }
        d.world = (*worlds)[i];
        if (i && i <= model->wheels.size())
            wheelArch::Apply(d, draws_[ghostDrawStart_].world, *model, model->wheels[i - 1]);
        if (cut || wasHidden) d.prevWorld = d.world;
        d.flags &= ~uint32_t(kDrawHidden);
    }
    if (complete) PresentWheels(&draws_[ghostDrawStart_], size_t(ghostModel_), reset);
}

void ScreamerScene::UsePlayerGhost()
{
    if (playerGhost_.empty()) return;
    // Hide any surplus parts of the old ghost. Draw offsets and the ray
    // tracing instance map must stay fixed for the duration of this event.
    PlaceGhost(nullptr, true);
    ghostModel_ = 0;
    ghostBody_ = {};
    ghostDrawCount_ = playerGhost_.size();
    std::copy(playerGhost_.begin(), playerGhost_.end(), draws_.begin() + ghostDrawStart_);
}

size_t ScreamerScene::KeepCarsOnly()
{
    // The terrain blend belongs to the dropped track (course legs carry their own).
    blendLayers_.clear();
    if (hd_.rgba.empty()) hd_ = HdTexturePack{};
    size_t freed = 0;
    // The track part and every vertex only it uses (the exporter writes the track's first; the
    // fork details of a leg are appended after the cars'): the rest is compacted and renumbered.
    const uint32_t t0 = track_.indexStart, t1 = track_.indexStart + track_.indexCount;
    if (track_.indexCount > 0 && t1 <= indices_.size())
    {
        std::vector<uint32_t> remap(vertices_.size(), UINT32_MAX);
        for (size_t i = 0; i < indices_.size(); ++i)
            if (i < t0 || i >= t1) remap[indices_[i]] = 0;
        std::vector<Vertex> kept;
        for (size_t v = 0; v < vertices_.size(); ++v)
            if (remap[v] == 0)
            {
                remap[v] = static_cast<uint32_t>(kept.size());
                kept.push_back(vertices_[v]);
            }
        std::vector<uint32_t> idx;
        idx.reserve(indices_.size() - track_.indexCount);
        for (size_t i = 0; i < indices_.size(); ++i)
            if (i < t0 || i >= t1) idx.push_back(remap[indices_[i]]);
        freed += (vertices_.size() - kept.size()) * sizeof(Vertex) + size_t(track_.indexCount) * 4;
        vertices_ = std::move(kept);
        indices_ = std::move(idx);
        auto shift = [&](MeshRange& m) { if (m.indexStart >= t1) m.indexStart -= track_.indexCount; };
        for (CarModel& m : models_)
        {
            shift(m.body);
            shift(m.contactShell);
            shift(m.glass);
            shift(m.lamps);
            for (Wheel& w : m.wheels) shift(w.mesh);
        }
        track_ = MeshRange{};
        obstaclePreview_ = {};
        // Realistic vegetation (VEG1) belongs to the dropped track: its vertex and classic-plant
        // ranges are gone (course mode draws the legs' plants from their slots). So do its surfaces.
        vegetation_ = VegetationData{};
        surfaces_ = SurfaceData{};
    }
    // HD pack: only the rectangles the cars use (with their gutters), shelf-packed into a small
    // atlas; every material keeps its index.
    if (!hd_.rgba.empty())
    {
        const uint32_t count = hd_.materials ? hd_.materials : static_cast<uint32_t>(hd_.rects.size() / 4);
        std::vector<bool> used(count, false);
        for (const Vertex& v : vertices_)
        {
            const uint32_t m = (v.pattern >> 16) & kHdMaterialMask;
            if (m > 0 && m <= count) used[m - 1] = true;
        }
        // Packed at the pack's own width: the result is never larger in either direction.
        const uint32_t kGutter = 16, kWidth = hd_.width;
        struct Tile { uint32_t m, x, y, w, h, nx = 0, ny = 0; };
        std::vector<Tile> tiles;
        for (uint32_t m = 0; m < count; ++m)
        {
            if (!used[m]) continue;
            const uint32_t* r = &hd_.rects[4 * m];
            const uint32_t x0 = r[0] >= kGutter ? r[0] - kGutter : 0, y0 = r[1] >= kGutter ? r[1] - kGutter : 0;
            const uint32_t x1 = std::min(hd_.width, r[0] + r[2] + kGutter), y1 = std::min(hd_.height, r[1] + r[3] + kGutter);
            tiles.push_back({m, x0, y0, x1 - x0, y1 - y0});
        }
        std::vector<size_t> order(tiles.size());
        for (size_t i = 0; i < order.size(); ++i) order[i] = i;
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b) { return tiles[a].h > tiles[b].h; });
        uint32_t x = 0, y = 0, shelf = 0, width = 0;
        bool fits = true;
        for (size_t i : order)
        {
            Tile& t = tiles[i];
            if (t.w > kWidth) fits = false;
            if (x + t.w > kWidth)
            {
                x = 0;
                y += shelf;
                shelf = 0;
            }
            t.nx = x;
            t.ny = y;
            x += (t.w + 15) & ~15u;
            shelf = std::max(shelf, (t.h + 15) & ~15u);
            width = std::max(width, std::min(kWidth, x));
        }
        const uint32_t height = y + shelf;
        if (fits && !tiles.empty() && width <= hd_.width && height < hd_.height)
        {
            HdTexturePack pack;
            pack.width = width;
            pack.height = height;
            pack.rgba.assign(size_t(width) * height * 4, 0);
            pack.rects.assign(size_t(count) * 4, 0);
            pack.materials = count;
            for (const Tile& t : tiles)
            {
                for (uint32_t row = 0; row < t.h; ++row)
                    std::memcpy(&pack.rgba[(size_t(t.ny + row) * width + t.nx) * 4],
                                &hd_.rgba[(size_t(t.y + row) * hd_.width + t.x) * 4], size_t(t.w) * 4);
                const uint32_t* r = &hd_.rects[4 * t.m];
                uint32_t* q = &pack.rects[4 * t.m];
                q[0] = t.nx + (r[0] - t.x);
                q[1] = t.ny + (r[1] - t.y);
                q[2] = r[2];
                q[3] = r[3];
            }
            freed += hd_.rgba.size() - pack.rgba.size();
            LogInfo("Cars only: HD pack %ux%u -> %ux%u (%zu of %u materials)", hd_.width, hd_.height, width, height,
                    tiles.size(), count);
            hd_ = std::move(pack);
        }
    }
    LogInfo("Cars only: %zu vertices, %zu indices left, %.1f MB freed", vertices_.size(), indices_.size(),
            freed / 1048576.0);
    return freed;
}

ScreamerScene::PathFrame ScreamerScene::SamplePath(const Path& p, float distance)
{
    const size_t n = p.points.size();
    auto at = [&](float dd) {
        float d = std::fmod(dd, p.length);
        if (d < 0.0f) d += p.length;
        size_t lo = 0, hi = p.dist.size() - 1;
        while (hi - lo > 1)
        {
            size_t mid = (lo + hi) / 2;
            if (p.dist[mid] <= d) lo = mid;
            else hi = mid;
        }
        const float seg = p.dist[lo + 1] - p.dist[lo];
        const float a = seg > 0.0f ? (d - p.dist[lo]) / seg : 0.0f;
        return XMVectorLerp(XMLoadFloat3(&p.points[lo % n]), XMLoadFloat3(&p.points[(lo + 1) % n]), a);
    };
    auto bankAt = [&](float dd) {
        if (p.bank.empty()) return 0.0f;
        float d = std::fmod(dd, p.length);
        if (d < 0.0f) d += p.length;
        const size_t k = static_cast<size_t>(std::upper_bound(p.dist.begin(), p.dist.end(), d) - p.dist.begin());
        const size_t lo = k == 0 ? 0 : k - 1;
        const float seg = p.dist[lo + 1] - p.dist[lo];
        const float a = seg > 0.0f ? (d - p.dist[lo]) / seg : 0.0f;
        return p.bank[lo % n] + (p.bank[(lo + 1) % n] - p.bank[lo % n]) * a;
    };

    PathFrame f;
    XMStoreFloat3(&f.pos, at(distance));
    XMStoreFloat3(&f.fwd, XMVector3Normalize(at(distance + 2.0f) - at(distance - 2.0f)));
    XMStoreFloat3(&f.fwdFlat, XMVector3Normalize(XMVectorSetY(at(distance + 6.0f) - at(distance - 6.0f), 0.0f)));
    f.bank = bankAt(distance);
    return f;
}

// ---- Car lamps (lighting / weather) ------------------------------------------------------
//
// The lit areas are found on the textures: headlights are the bright, unsaturated texels on
// the forward-facing faces of the nose (the nose is -Z in model space); brake lights are the
// bright red texels of the lit lamp part (kind 4), car 6's exhaust the bright texels of its
// kind 5 part. Each side (x > 0, x < 0) gives one lamp: weighted centroid, spread, normal.
void ScreamerScene::FindLamps(CarModel& m) const
{
    // Body-only fits retain the original painted panels as their contact shell.
    // Sample those panels before added liners and denser trim bias the nose.
    // Reconstructed wheelhouses have their own lamp treatment on the visible shell.
    const MeshRange shell = !m.reconstructed && m.contactShell.indexCount ? m.contactShell : m.Shell();
    // The car's extent along its axis: within 2.2 m of the axles. The night cars (MAP4) carry
    // painted light beams reaching far ahead in their body mesh; triangles leaving this window
    // are not part of the car.
    float zMin = -1e9f, zMax = 1e9f;
    if (!m.wheels.empty())
    {
        float zf = 0.0f, zr = 0.0f;
        for (const Wheel& w : m.wheels)
        {
            zf = std::min(zf, w.offset.z);
            zr = std::max(zr, w.offset.z);
        }
        zMin = zf - 2.2f;
        zMax = zr + 2.2f;
    }
    auto texel = [&](const Vertex& v, float u, float vv) -> XMFLOAT3 {
        const uint32_t pattern = v.pattern & 0xFFu;
        if ((pattern == kPatternAtlas || pattern == kPatternAtlasAlpha) && atlasW_ == 256)
        {
            const int maxU = int(v.texSize & 0xFFFFu), maxV = int(v.texSize >> 16);
            const int tu = std::clamp(int(std::floor(u * float(maxU + 1) / 256.0f)), 0, maxU);
            const int tv = std::clamp(int(std::floor(vv * float(maxV + 1) / 256.0f)), 0, maxV);
            const size_t addr = size_t(v.texBase) + size_t(tv) * 256 + size_t(tu);
            if ((addr + 1) * 4 <= atlas_.size())
            {
                const uint8_t* p = &atlas_[addr * 4];
                return XMFLOAT3(p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f);
            }
        }
        return XMFLOAT3((v.color & 255) / 255.0f, ((v.color >> 8) & 255) / 255.0f, ((v.color >> 16) & 255) / 255.0f);
    };
    struct Side
    {
        XMVECTOR p = XMVectorZero(), p2 = XMVectorZero(), n = XMVectorZero();
        float w = 0.0f;
    };
    // facing: -1 = lamps shining towards -Z (nose), +1 = towards +Z (tail).
    auto gather = [&](const MeshRange& r, float facing, auto&& weight, Side sides[2],
                      uint32_t offBase = UINT32_MAX, int bodyGrid = 8) {
        // Small lamp overlays and ambiguous front pairs need finer sampling.
        const int grid = offBase == UINT32_MAX ? bodyGrid : 32;
        const float samples = float(grid * (grid + 1) / 2);
        for (uint32_t t = 0; t + 2 < r.indexCount; t += 3)
        {
            const Vertex& a = vertices_[indices_[r.indexStart + t]];
            const Vertex& b = vertices_[indices_[r.indexStart + t + 1]];
            const Vertex& c = vertices_[indices_[r.indexStart + t + 2]];
            if ((a.pattern >> kSurfaceTagShift) == kCarMatteSurfaceTag) continue;
            const XMVECTOR pa = XMLoadFloat3(&a.pos), pb = XMLoadFloat3(&b.pos), pc = XMLoadFloat3(&c.pos);
            if (std::min(a.pos.z, std::min(b.pos.z, c.pos.z)) < zMin || std::max(a.pos.z, std::max(b.pos.z, c.pos.z)) > zMax)
                continue;
            const XMVECTOR cr = XMVector3Cross(pb - pa, pc - pa);
            const float len = XMVectorGetX(XMVector3Length(cr));
            if (len < 1e-6f) continue;
            XMVECTOR n = XMVectorScale(cr, 1.0f / len);
            if (XMVectorGetZ(n) * facing < 0.0f) n = XMVectorNegate(n);
            const float sampleArea = 0.5f * len / samples;
            for (int i = 0; i < grid; ++i)
                for (int j = 0; i + j < grid; ++j)
                {
                    const float u = (float(i) + 1.0f / 3.0f) / float(grid), v = (float(j) + 1.0f / 3.0f) / float(grid);
                    const XMVECTOR p = pa + XMVectorScale(pb - pa, u) + XMVectorScale(pc - pa, v);
                    const float tu = a.uv.x + (b.uv.x - a.uv.x) * u + (c.uv.x - a.uv.x) * v;
                    const float tv = a.uv.y + (b.uv.y - a.uv.y) * u + (c.uv.y - a.uv.y) * v;
                    const XMFLOAT3 col = texel(a, tu, tv);
                    float w = weight(col, p, n) * sampleArea;
                    if (offBase != UINT32_MAX)
                    {
                        // Centre the glow on the same lenses as the emissive overlay.
                        Vertex body = a;
                        body.texBase = offBase;
                        const XMFLOAT3 off = texel(body, tu, tv);
                        w *= rearLamp::RearLampMask(col.x, std::max(col.y, col.z), off.x, std::max(off.y, off.z),
                                                    1.0f, 0.0f);
                    }
                    if (w <= 0.0f) continue;
                    Side& s = sides[XMVectorGetX(p) >= 0.0f ? 0 : 1];
                    s.p += XMVectorScale(p, w);
                    s.p2 += XMVectorScale(p * p, w);
                    s.n += XMVectorScale(n, w);
                    s.w += w;
                }
        }
    };
    auto smooth = [](float e0, float e1, float x) {
        const float t = std::clamp((x - e0) / (e1 - e0), 0.0f, 1.0f);
        return t * t * (3.0f - 2.0f * t);
    };
    auto finish = [](const Side& s, float facing, std::vector<LampSpot>& out) {
        if (s.w <= 1e-6f) return;
        LampSpot l;
        const XMVECTOR c = XMVectorScale(s.p, 1.0f / s.w);
        const XMVECTOR var = XMVectorMax(XMVectorScale(s.p2, 1.0f / s.w) - c * c, XMVectorZero());
        XMStoreFloat3(&l.pos, c);
        l.size = std::clamp(std::sqrt(XMVectorGetX(var) + XMVectorGetY(var) + XMVectorGetZ(var)) * 1.3f,
                            0.06f, frontLamp::kMaxRadius);
        // Mostly along the car's axis, slightly down, a little towards the lamp face.
        const XMVECTOR axis = XMVectorSet(0.0f, -0.05f, facing, 0.0f);
        XMStoreFloat3(&l.axis, XMVector3Normalize(XMVectorLerp(axis, XMVector3Normalize(s.n), 0.2f)));
        out.push_back(l);
    };

    // Body extents: triangles inside the axle window.
    XMVECTOR lo = XMVectorReplicate(1e9f), hi = XMVectorReplicate(-1e9f);
    float headFacing = 0.25f;
    for (uint32_t t = 0; t + 2 < shell.indexCount; t += 3)
    {
        const XMFLOAT3* v[3];
        for (int j = 0; j < 3; ++j)
        {
            const Vertex& vertex = vertices_[indices_[shell.indexStart + t + j]];
            v[j] = &vertex.pos;
            if ((vertex.pattern >> kSurfaceTagShift) == kCarMatteSurfaceTag) headFacing = 0.5f;
        }
        if (std::min(v[0]->z, std::min(v[1]->z, v[2]->z)) < zMin || std::max(v[0]->z, std::max(v[1]->z, v[2]->z)) > zMax)
            continue;
        for (int j = 0; j < 3; ++j)
        {
            lo = XMVectorMin(lo, XMLoadFloat3(v[j]));
            hi = XMVectorMax(hi, XMLoadFloat3(v[j]));
        }
    }
    if (shell.indexCount == 0 || XMVectorGetX(lo) > XMVectorGetX(hi)) return;
    const float zFront = XMVectorGetZ(lo), yLow = XMVectorGetY(lo), yHigh = XMVectorGetY(hi);

    // Headlights: bright texels on forward nose faces, not a white race number on the
    // sloped bonnet (retessellation must not turn its extra samples into a headlight).
    auto inNose = [&](const XMVECTOR p, const XMVECTOR n) {
        const float y = XMVectorGetY(p);
        return XMVectorGetZ(p) < zFront + 0.9f && XMVectorGetZ(p) > zFront - 0.05f && y > yLow + 0.05f &&
               y < yLow + 0.62f * (yHigh - yLow) && -XMVectorGetZ(n) > headFacing;
    };
    Side heads[2];
    gather(shell, -1.0f, [&](const XMFLOAT3& c, XMVECTOR p, XMVECTOR n) {
        if (!inNose(p, n)) return 0.0f;
        const float lum = 0.3f * c.x + 0.59f * c.y + 0.11f * c.z;
        const float sat = std::max(c.x, std::max(c.y, c.z)) - std::min(c.x, std::min(c.y, c.z));
        return smooth(0.55f, 0.85f, lum) * (1.0f - smooth(0.15f, 0.4f, sat));
    }, heads);
    const bool painted = heads[0].w > 1e-6f && heads[1].w > 1e-6f;
    if (!painted)
    {
        // No painted lamps found: the centre of each half of the nose tip.
        heads[0] = heads[1] = Side{};
        gather(shell, -1.0f, [&](const XMFLOAT3&, XMVECTOR p, XMVECTOR) {
            const float y = XMVectorGetY(p);
            return XMVectorGetZ(p) < zFront + 0.5f && XMVectorGetZ(p) > zFront - 0.05f && y < yLow + 0.62f * (yHigh - yLow)
                       ? 1.0f
                       : 0.0f;
        }, heads);
    }
    for (const Side& s : heads) finish(s, -1.0f, m.heads);
    const float halfWidth = std::max(-XMVectorGetX(lo), XMVectorGetX(hi));
    if (painted && m.finishCandidate && !m.reconstructed && m.contactShell.indexCount && halfWidth > 0.0f)
    {
        frontLamp::Refine(m.heads, [&](LampLens panel) {
            Side outer[2];
            gather(shell, -1.0f, [&](const XMFLOAT3& c, XMVECTOR p, XMVECTOR n) {
                if (!inNose(p, n)) return 0.0f;
                const float lateral = std::fabs(XMVectorGetX(p)) / halfWidth;
                return frontLamp::Matches(panel, lateral, -XMVectorGetZ(n), std::min({c.x, c.y, c.z}),
                                          std::max({c.x, c.y, c.z})) ? 1.0f : 0.0f;
            }, outer, UINT32_MAX, 32);
            std::vector<LampSpot> pair;
            for (Side& side : outer)
            {
                // Keep the lateral cant and dipped aim. The slope of a
                // painted cover would otherwise point the beam skyward.
                side.n = XMVectorSetY(side.n, 0.0f);
                finish(side, -1.0f, pair);
            }
            return pair;
        });
    }

    // Brake lights / exhaust glow: bright texels of the lit lamp part.
    if (m.lamps.indexCount > 0)
    {
        Side rears[2];
        const bool exhaust = m.lampKind == 5;
        const uint32_t offBase = exhaust ? UINT32_MAX : rearLamp::PairedBase(m.lamps, m.body, vertices_, indices_);
        gather(m.lamps, 1.0f, [&](const XMFLOAT3& c, XMVECTOR, XMVECTOR) {
            const float mx = std::max(c.x, std::max(c.y, c.z));
            if (exhaust) return smooth(0.45f, 0.85f, mx);
            return smooth(0.08f, 0.35f, c.x - std::max(c.y, c.z)) * smooth(0.3f, 0.7f, c.x);
        }, rears, offBase);
        if (rears[0].w <= 1e-6f && rears[1].w <= 1e-6f)
            gather(m.lamps, 1.0f, [](const XMFLOAT3&, XMVECTOR, XMVECTOR) { return 1.0f; }, rears);
        for (const Side& s : rears) finish(s, 1.0f, m.rears);
    }
    else
    {
        // No lit lamp part in this export (older .scrm): the red texels on the tail faces, or
        // the centre of each half of the tail. They light the road and glow; no lamp faces are
        // drawn lit (that needs the lamp part).
        const float zBack = XMVectorGetZ(hi);
        auto inTail = [&](const XMVECTOR p, const XMVECTOR n) {
            const float y = XMVectorGetY(p);
            return XMVectorGetZ(p) > zBack - 0.9f && XMVectorGetZ(p) < zBack + 0.05f && y > yLow + 0.05f &&
                   y < yLow + 0.8f * (yHigh - yLow) && XMVectorGetZ(n) > 0.25f;
        };
        Side rears[2];
        gather(shell, 1.0f, [&](const XMFLOAT3& c, XMVECTOR p, XMVECTOR n) {
            if (!inTail(p, n)) return 0.0f;
            return smooth(0.08f, 0.3f, c.x - std::max(c.y, c.z)) * smooth(0.25f, 0.6f, c.x);
        }, rears);
        if (rears[0].w <= 1e-6f || rears[1].w <= 1e-6f)
        {
            rears[0] = rears[1] = Side{};
            gather(shell, 1.0f, [&](const XMFLOAT3&, XMVECTOR p, XMVECTOR n) { return inTail(p, n) ? 1.0f : 0.0f; },
                   rears);
        }
        for (const Side& s : rears) finish(s, 1.0f, m.rears);
    }
}

void ScreamerScene::UpdateLamps()
{
    lamps_.clear();
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const CarModel& m = models_[k % models_.size()];
        const CarState& c = cars_[k];
        const XMMATRIX world = XMLoadFloat4x4(&draws_[carDrawStart_[k]].world);
        size_t lens = 0;
        auto add = [&](const LampSpot& s, LampKind kind, float on) {
            if (kind != LampKind::Exhaust && damage_.LensBroken(k, lens++)) return;
            CarLamp l;
            XMStoreFloat3(&l.pos, XMVector3TransformCoord(XMLoadFloat3(&s.pos), world));
            XMStoreFloat3(&l.dir, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&s.axis), world)));
            l.size = s.size;
            l.lens = s.lens;
            l.on = on;
            l.kind = kind;
            l.car = static_cast<uint32_t>(k);
            l.speed = c.v;
            l.inTunnel = c.inTunnel;
            lamps_.push_back(l);
        };
        const float on = c.RunningLights(lampsOn_);
        for (const LampSpot& s : m.heads) add(s, LampKind::Head, on);
        const bool exhaust = m.lampKind == 5;
        const float rearOn = exhaust ? (c.thrust ? 1.0f : 0.0f) : (c.braking ? 1.0f : tailLevel_ * on);
        for (const LampSpot& s : m.rears) add(s, exhaust ? LampKind::Exhaust : LampKind::Brake, rearOn);
    }
    // Tunnel fixtures, street lamps, floodlights: the kTunnelFixturesLit nearest (last frame's
    // camera), two per group: BuildLocalLights takes at most two fixture lights per group and
    // ranks the groups by distance with the cars (lightCars nearest, 16 lights at most), so two
    // groups leave the nearest cars their headlights. Lit only when the lamps light (Environment
    // lampLight).
    PickFixtureLights(fixtureLights_, camera_, kTunnelFixturesLit, kTunnelFixtureGroups, lamps_, kPoolFixtures,
                      kPoolLampCar); // + lighting-tuning's 24 unshadowed pools
}

// The fixture lights that get a real light this frame (ScreamerScene, CourseScene): nearest to
// the point kFixtureFocus metres ahead of the camera (what the view shows: the lamps behind the
// chase camera light nothing it sees), a fixture with a longer range counting as nearer by
// range / 16 m (floodlights reach the road from their masts), none beyond kTunnelFixtureReach x
// that factor. Appended to out with "car" ids base + k / 2 (pairs); the next `pools` ones with
// car id poolCar (feat/lighting-tuning's unshadowed fixture pools, kPoolLampCar / kPoolFixtures).
void ScreamerScene::PickFixtureLights(const std::vector<CarLamp>& all, const CameraState& cam, size_t count,
                                      uint32_t base, std::vector<CarLamp>& out, size_t pools, uint32_t poolCar)
{
    if (all.empty() || count == 0) return;
    const XMVECTOR eye = XMLoadFloat3(&cam.eye);
    XMVECTOR fwd = XMLoadFloat3(&cam.target) - eye;
    const float len = XMVectorGetX(XMVector3Length(fwd));
    fwd = len > 1e-4f ? XMVectorScale(fwd, 1.0f / len) : XMVectorZero();
    const XMVECTOR focus = eye + XMVectorScale(fwd, kFixtureFocus);
    std::vector<std::pair<float, size_t>> nearest;
    for (size_t i = 0; i < all.size(); ++i)
    {
        const float w = std::max(1.0f, all[i].range / 16.0f);
        const float d = XMVectorGetX(XMVector3Length(XMLoadFloat3(&all[i].pos) - focus)) / w;
        if (d < kTunnelFixtureReach) nearest.push_back({d, i});
    }
    const size_t n = std::min(count, nearest.size());
    const size_t m = std::min(count + pools, nearest.size());
    std::partial_sort(nearest.begin(), nearest.begin() + m, nearest.end());
    for (size_t k = 0; k < m; ++k)
    {
        CarLamp l = all[nearest[k].second];
        l.car = k < n ? base + static_cast<uint32_t>(k / 2) : poolCar;
        out.push_back(l);
    }
}

// <track>_lights.bin next to the .scrm (tools/props3d.py write_lights, tools/street_lamps.py
// write_lights): "SCFX", u32 version 1, count, record size (80 or 96); per light float pos[3],
// dir[3] (spot axis), normal[3], axis[3], half[2] (lens half length / width, m), u32 rgba, u32
// group, float throw (distance to the lit road, m), pad[3]; records of 96 bytes then u32 kind (0
// tunnel fixture, 1 street lamp, 2 wall lamp, 3 floodlight), float cone (outer half angle, deg),
// range (m), gain (0 = defaults). Missing file: no fixture lights (the lenses still glow:
// pattern 7, unlit).
static std::vector<CarLamp> ReadFixtureList(const std::wstring& scrmPath, uint32_t kinds[4],
                                             std::vector<s2lighting::Fixture>* tags)
{
    std::vector<CarLamp> out;
    const size_t dot = scrmPath.find_last_of(L'.');
    const std::wstring path = (dot == std::wstring::npos ? scrmPath : scrmPath.substr(0, dot)) + L"_lights.bin";
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f) return out;
    const std::streamoff bytes = f.tellg();
    if (bytes < 16 || bytes > (8 << 20)) return out;
    f.seekg(0);
    std::vector<uint8_t> data(static_cast<size_t>(bytes));
    if (!f.read(reinterpret_cast<char*>(data.data()), bytes)) return out;
    Reader r{data};
    char magic[4];
    r.Bytes(magic, 4);
    const uint32_t version = r.U32(), count = r.U32(), size = r.U32();
    if (!r.ok || std::memcmp(magic, "SCFX", 4) != 0 || version != 1 || size < 68 || count > 65536)
    {
        LogWarn("%s: unsupported fixture light list", WideToUtf8(path).c_str());
        return out;
    }
    for (uint32_t i = 0; i < count && r.ok; ++i)
    {
        const size_t start = r.p;
        float v[14];
        for (float& x : v) x = r.F32();
        const uint32_t rgba = r.U32();
        const uint32_t group = r.U32();
        const float throwM = r.F32();
        uint32_t kind = 0;
        float cone = 0.0f, range = 0.0f, gain = 0.0f;
        if (size >= 96)
        {
            r.p = start + 80;
            kind = r.U32();
            cone = r.F32();
            range = r.F32();
            gain = r.F32();
        }
        r.p = start + size;
        if (!r.ok || r.p > data.size()) break;
        CarLamp l;
        l.pos = XMFLOAT3(v[0], v[1], v[2]);
        l.dir = XMFLOAT3(v[3], v[4], v[5]);
        l.size = v[13]; // lens half width
        // A crown 6.7 m above the road gets the light a gantry board gets from 3.5 m: on scales
        // the fixture intensity by the falloff 1 / (1 + k (d / range)^2) of the look's defaults
        // (lampFalloff 25, fixtureRange 16 m, or the light's own range), 1..3, times its gain.
        const float R = range > 0.0f ? range : 16.0f;
        const auto fall = [R](float d) { return 1.0f + 25.0f * (d / R) * (d / R); };
        l.on = (throwM > 0.0f ? std::clamp(fall(throwM) / fall(3.5f), 1.0f, 3.0f) : 1.0f) * (gain > 0.0f ? gain : 1.0f);
        l.reach = throwM; // lighting-tuning: the fixture's reach (range fallback max(fixtureRange, 1.6 x reach))
        l.kind = LampKind::Fixture;
        l.cone = cone;
        l.range = range;
        if (kind != 0)
        {
            // Street lamps and floods: the lens colour, brightest channel 1 (tunnel fixtures keep
            // the warm white BuildLocalLights always gave them).
            const float c[3] = {float(rgba & 255u), float((rgba >> 8) & 255u), float((rgba >> 16) & 255u)};
            const float m = std::max(1.0f, std::max(c[0], std::max(c[1], c[2])));
            l.tint = XMFLOAT3(c[0] / m, c[1] / m, c[2] / m);
        }
        if (kinds) ++kinds[std::min(kind, 3u)];
        if (tags) tags->push_back({kind, group});
        out.push_back(l);
    }
    if (tags && (out.size() != count || r.p != data.size())) tags->clear();
    return out;
}

std::vector<CarLamp> ScreamerScene::ReadFixtureLights(const std::wstring& scrmPath, uint32_t kinds[4])
{
    return ReadFixtureList(scrmPath, kinds, nullptr);
}

static std::vector<s2lighting::Placement> ReadStreetLamps(const std::wstring& scrmPath, size_t lights)
{
    const std::filesystem::path scene(scrmPath);
    const auto file = scene.parent_path() / (scene.stem().wstring() + L"_lamps.json");
    std::ifstream f(file, std::ios::binary | std::ios::ate);
    const std::streamoff bytes = f.tellg();
    if (bytes <= 0 || bytes > (1 << 20)) return {};
    f.seekg(0);
    std::string text(static_cast<size_t>(bytes), '\0');
    Json doc;
    if (!f.read(text.data(), bytes) || !Json::Parse(text, doc)) return {};
    const Json& summary = doc["summary"];
    const auto& entries = doc["placements"].Items();
    if (summary["lights"].Number() != lights || summary["lamps"].Number() != entries.size() ||
        entries.empty() || entries.size() > lights) return {};
    std::vector<s2lighting::Placement> lamps;
    uint64_t total = 0;
    auto number = [](const Json& j) {
        const double n = j.Number(-1);
        return n >= 0 && n <= UINT32_MAX && n == std::floor(n) ? uint32_t(n) : UINT32_MAX;
    };
    for (const auto& entry : entries)
    {
        const uint32_t count = number(entry["tris"]), group = number(entry["group"]);
        if (!count || count == UINT32_MAX || group == UINT32_MAX) return {};
        lamps.push_back({count, {number(entry["kind"]), group}});
        total += count;
    }
    if (summary["triangles"].Number() != total) return {};
    return lamps;
}

void ScreamerScene::LoadFixtureLights(const std::wstring& scrmPath)
{
    const bool secondGame = surfaces_.game == 2;
    const auto scene = s2lighting::FixtureScene(scrmPath, secondGame);
    uint32_t kinds[4] = {};
    std::vector<s2lighting::Fixture> tags;
    fixtureLights_ = ReadFixtureList(scene, kinds, secondGame ? &tags : nullptr);
    if (tags.size() > kinds[0])
    {
        const auto lamps = ReadStreetLamps(scene, tags.size() - kinds[0]);
        if (s2lighting::MatchFixtures(tags, kinds[0], lamps) &&
            s2lighting::ExcludeStreetLamps(vertices_, indices_, track_, lamps))
        {
            LogInfo("S2: excluded %zu supplemental lamps and %zu lights", lamps.size(), tags.size() - kinds[0]);
            fixtureLights_.resize(kinds[0]);
            kinds[1] = kinds[2] = kinds[3] = 0;
        }
    }
    if (!fixtureLights_.empty())
        LogInfo("Tunnel fixtures: %zu lights (tunnel %u, street lamps %u, wall lamps %u, floodlights %u)",
                fixtureLights_.size(), kinds[0], kinds[1], kinds[2], kinds[3]);
}

ScreamerScene::DriveState ScreamerScene::CarDrive(size_t k) const
{
    const CarState& c = cars_[k];
    return DriveState{c.s, c.v, c.aLong, c.slip, c.lateral, paths_[c.path].length, c.braking};
}

void ScreamerScene::LampCarPose(size_t k, XMFLOAT3& pos, XMFLOAT3& fwd, XMFLOAT3& up) const
{
    // The chassis frame the simulation placed the car with (feat/physics: racing line, lateral
    // offset, slip and contact yaw, road normal under the wheels; a player's driver for external
    // cars), not the body draw matrix the lamps are placed from (it adds roll, pitch and the
    // model's facing).
    const CarState& c = cars_[k];
    pos = c.pos;
    fwd = c.fwd;
    up = c.up;
}

float ScreamerScene::Curvature(const Path& p, float distance)
{
    constexpr float kHalf = 5.0f;
    const PathFrame a = SamplePath(p, distance - kHalf);
    const PathFrame b = SamplePath(p, distance + kHalf);
    const XMVECTOR fa = XMLoadFloat3(&a.fwdFlat);
    const XMVECTOR fb = XMLoadFloat3(&b.fwdFlat);
    const float cross = XMVectorGetY(XMVector3Cross(fa, fb)); // > 0: turning right (LH, y up)
    const float dot = XMVectorGetX(XMVector3Dot(fa, fb));
    return std::atan2(cross, dot) / (2.0f * kHalf);
}

void ScreamerScene::RestartRace()
{
    ShowReplay(nullptr, 0.0);
    replayShown_ = -1;
    replaySeen_.clear();
    PlaceGhost(nullptr, true);

    // Restore existing buffers in place. In particular the environment
    // queues the index edits needed to show the original walls again.
    if (damage_.Ready()) damage_.RepairAll();
    ResetEnvironment();
    damageTime_ = envTime_ = -1.0;
    damageCheckpoint_ = scorchCheckpoint_ = envDumpCheckpoint_ = 0;
    damagePrevPos_.clear();
    damageEvents_.clear();
    mirrorContacts_.clear();
    damageSmokers_ = 0;
    scorchPlumes_.clear();
    emitters_.clear();
    tyres_.clear();
    thrusters_.clear();
    contacts_.clear();
    stepContacts_.clear();
    externalResponded_.clear();
    propCues_ = 0;

    // A restart is a camera cut even if the old and new clocks coincide.
    firstUpdate_ = true;
    camera_ = {};
    fixedStart_ = speedFovTime_ = cockpitTime_ = -1.0;
    speedFovShare_ = 0.0f;
    cockpitAnim_.assign(cars_.size(), CockpitAnim{});
    cockpitPrevVel_.clear();
    cockpitLight_ = {};
    const int laps = telemetry_.laps;
    telemetry_ = {};
    telemetry_.laps = laps;
    telemetry_.cars = static_cast<int>(cars_.size());
    // This also restores props, invokes the session's grid callback and
    // resets suspension, collisions and rival spacing on the loaded lines.
    ResetSimulation();
}

void ScreamerScene::ResetSimulation()
{
    for (CarState& c : cars_)
    {
        const float top = c.topSpeed, grip = c.grip, pace = c.pace;
        const bool external = c.external, ownContacts = c.ownContacts;
        c = CarState{};
        c.topSpeed = top;
        c.grip = grip;
        c.pace = pace;
        c.external = external;
        c.ownContacts = ownContacts;
    }
    simTime_ = 0.0;
    lapStart_ = 0.0f;
    lastLap_ = 1;
    if (knock_.Count() > 0) // knock-over props standing again, their lights on
    {
        knock_.Reset();
        propCues_ = 0;
        UpdateKnockLights();
    }
    telemetry_.bestLap = 0.0f;
    if (onReset) onReset(); // player / network cars back on the grid (their drivers set the pose)
    ResetCollisions();      // racing lines, chassis on the road, contact state, grid check
}

void ScreamerScene::Step(float dt)
{
    // Racing-line frame (horizontal) of every car, for spacing.
    const XMVECTOR worldUp = XMVectorSet(0, 1, 0, 0);
    XMFLOAT3 lineFwd[kMaxCars], lineRight[kMaxCars];
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        // Also for a car driven from outside (player, network): the line frame at its progress
        // (the AI's manners judge who yields from both cars' lines).
        const PathFrame f = SamplePath(paths_[cars_[k].path], cars_[k].s);
        const XMVECTOR fwd = XMVector3Normalize(XMVectorSetY(XMLoadFloat3(&f.fwd), 0.0f));
        XMStoreFloat3(&lineFwd[k], fwd);
        XMStoreFloat3(&lineRight[k], XMVector3Normalize(XMVector3Cross(worldUp, fwd)));
    }

    for (size_t k = 0; k < cars_.size(); ++k)
    {
        CarState& c = cars_[k];
        if (c.external) continue; // pos / fwd / right / up set by its driver
        const Path& p = paths_[c.path];
        const CarModel& m = models_[k % models_.size()];
        const bool driven = simTime_ >= c.scriptUntil; // crash test: launched cars coast first

        // Target speed: the most demanding corner ahead within braking distance. A banked
        // corner helps: the tyres only supply what gravity along the banked surface does not,
        // |v^2 k cos(b) - g sin(b)| <= grip.
        constexpr float kG = 9.81f;
        float vTarget = std::min(c.topSpeed, c.cap); // cap: course mode (finish, time out)
        const auto* rival = rivalPace_.At(k);
        if (rival)
        {
            const XMFLOAT3 pos = SamplePath(p, c.s).pos;
            bool behind = false;
            if (rivalPlayer_ < cars_.size())
            {
                const auto& player = cars_[rivalPlayer_];
                const auto& path = paths_[player.path];
                // A close pass needs the actual longitudinal gap. Farther
                // apart use lap progress, including the stagger of the grid.
                const XMVECTOR delta = XMLoadFloat3(&player.pos) - XMLoadFloat3(&c.pos);
                const float gap = player.s / path.length * p.length - c.s + gridStagger_[k];
                behind = std::fabs(gap) < 30.0f && XMVectorGetX(XMVector3LengthSq(delta)) < 30.0f * 30.0f
                             ? XMVectorGetX(XMVector3Dot(delta, XMLoadFloat3(&lineFwd[k]))) > 0.0f
                             : gap > 0.0f;
            }
            vTarget = std::min(c.cap, rivalPace_.Target(*rival, c.marker, pos.x, pos.z, behind));
        }
        else
        {
            const float look = 0.6f + c.v / 40.0f;
            for (float ahead : {6.0f, 18.0f, 32.0f, 50.0f})
            {
                const float sa = c.s + ahead * look / std::sqrt(GripScale()); // wet: look further ahead
                const float kap = Curvature(p, sa);
                if (std::fabs(kap) < 1e-4f) continue;
                const float b = SamplePath(p, sa).bank;
                const float avail = c.grip * GripScale() + kG * std::sin(b) * Sign(kap); // wet road: less grip
                vTarget = std::min(vTarget, std::sqrt(std::max(avail, 0.25f * c.grip) / (std::fabs(kap) * std::cos(b))));
            }
            // Fog banks: no faster than the driver can see (densest point at the car or ahead).
            if (fogBankCount_ > 0 && bankCaution_ > 0.0f)
            {
                float bank = 0.0f;
                for (float ahead : {0.0f, 25.0f, 50.0f})
                    bank = std::max(bank, FogBankDensity(fogBanks_, fogBankCount_, SamplePath(p, c.s + ahead).pos));
                if (bank > 0.0f)
                {
                    const float vMax = FogVisibilitySpeed(3.0f / (fogBase_ + bank), bankCaution_);
                    if (vMax < vTarget)
                    {
                        vTarget = vMax;
                        ++bankLimitedSteps_;
                    }
                }
            }
        }

        // Racing manners with the real footprints, anticipated (ScreamerCollision.cpp): edge
        // away from a car about to be alongside, follow one that cannot be cleared, keep off the
        // walls; back to the line when clear.
        const Manners manners = DriverManners(k, lineFwd, lineRight, dt);
        vTarget = std::min(vTarget, manners.vMax);
        if (driven) SteerToLateral(k, manners, dt); // across the road like a car (ScreamerCollision.cpp)

        const float accel = rival ? rival->accel : (12.0f * (1.0f - c.v / (c.topSpeed * 1.05f)) + 0.5f) * (1.0f - 0.15f * wetness_) * c.pace; // power / traction
        const float brake = rival ? rival->brake : 22.0f * GripScale();
        const float dv = vTarget - c.v;
        float a = dv > 0.0f ? std::min(accel, dv / dt) : std::max(-brake, dv / dt);
        if (!driven) a = -0.3f * Sign(c.v); // coasting (rolling resistance)
        c.aLong = Smooth(c.aLong, a, dt, 0.08f);
        c.v = c.v < 0.0f ? std::min(0.0f, c.v + brake * dt) : std::max(0.0f, c.v + a * dt); // < 0: rebound

        SettleContact(c, dt, driven); // slide and yaw from contacts (ScreamerCollision.cpp)
        c.s += c.v * dt;

        const float kappa = Curvature(p, c.s);
        // Lateral force the tyres must supply, in the plane of the (banked) road.
        const float bank = SamplePath(p, c.s).bank;
        const float aLat = c.v * c.v * kappa * std::cos(bank) - kG * std::sin(bank);

        // Lamps: brake lights while braking, car 6's exhaust while pulling hard (hysteresis).
        const bool wasBraking = c.braking;
        c.brakeHold = std::max(0.0f, c.brakeHold - dt);
        if (c.aLong < -4.0f)
        {
            if (!c.braking) c.brakeHold = 0.35f; // no flicker on short dabs
            c.braking = true;
        }
        else if (c.aLong > -0.5f && c.brakeHold <= 0.0f)
        {
            c.braking = false;
        }
        if (c.aLong > 3.0f) c.thrust = true;
        else if (c.aLong < 1.0f) c.thrust = false;
        // Power demand (thruster flame): the share of the available acceleration in use plus the
        // drag at speed; lifting off to brake drops it to idle.
        const float demand = a >= 0.0f ? a / accel + 0.5f * (c.v / c.topSpeed) * (c.v / c.topSpeed) : 0.0f;
        c.throttle = Smooth(c.throttle, Clamp(demand, 0.0f, 1.0f), dt, 0.12f);
        if (logLamps_ && k == followCar_ && c.braking != wasBraking)
            LogInfo("Brake lights %s at %.2f s (%.0f km/h)", c.braking ? "on" : "off", simTime_, c.v * kKmhPerMs);
        if (logLamps_ && k == followCar_ && (std::fabs(bank) > 0.12f) != c.banked)
        {
            c.banked = !c.banked;
            LogInfo("%s banked section at %.2f s: bank %.1f deg, curvature %.4f, road-plane lateral %.1f m/s2",
                    c.banked ? "Entering" : "Leaving", simTime_, bank * 57.2958f, kappa, aLat);
        }

        // Drift beyond ~60% of the grip, counter-steering; roll and pitch from the forces.
        // Wet: the tail steps out earlier and further, comes back more slowly, and fast cars wander
        // a little on the water (all 0 when dry).
        const float excess = std::fabs(aLat) - (0.6f - 0.2f * wetness_) * c.grip * GripScale();
        float slipTarget = excess > 0.0f ? Sign(aLat) * std::min(0.35f + 0.05f * wetness_, excess * 0.03f * (1.0f + 0.5f * wetness_)) : 0.0f;
        if (wetness_ > 0.0f)
            slipTarget += wetness_ * 0.03f * (c.v / c.topSpeed) * (c.v / c.topSpeed) * std::sin(c.s * 0.11f + float(k) * 1.7f);
        c.slip = Smooth(c.slip, slipTarget, dt, 0.30f * (1.0f + 0.5f * wetness_));
        c.roll = Smooth(c.roll, Clamp(aLat * 0.004f, -0.08f, 0.08f), dt, 0.12f);
        c.pitch = Smooth(c.pitch, Clamp(-c.aLong * 0.005f, -0.06f, 0.06f), dt, 0.15f);
        const float steerTarget =
            Clamp(std::atan(m.wheelbase * kappa) - 0.9f * c.slip - 0.6f * c.yawOfs, -0.55f, 0.55f);
        c.steer = Smooth(c.steer, steerTarget, dt, 0.06f);

        // Wheels: rolling plus wheelspin when pulling away hard.
        const float spinV = 22.0f + 10.0f * wetness_; // wet: wheelspin up to a higher speed, sooner
        const float spinTarget = (c.v < spinV && a > 6.0f * (1.0f - 0.4f * wetness_)) ? 40.0f * (1.0f - c.v / spinV) : 0.0f;
        c.wheelspin = Smooth(c.wheelspin, spinTarget, dt, 0.2f);
        float rf = 0.4f, rr = 0.4f;
        for (const Wheel& w : m.wheels) (w.front ? rf : rr) = w.radius;
        // Model coordinates: the nose is -Z, so rolling forward is a negative turn about X.
        c.spinFront -= c.v / rf * dt;
        c.spinRear -= (c.v / rr + c.wheelspin) * dt;
    }
}

void ScreamerScene::MeasureTreads(CarModel& m)
{
    // Tread of each tyre across the axle (its vertices are relative to the wheel centre, axle
    // along X): the wheel centre is the original part's pivot, often near one sidewall (on
    // AUTO00 the tread runs almost entirely to one side of it), so the contact patch is not there.
    // Original tyres (kind 2, not spinning) and the whole wheels of content packs (spinning,
    // flagged smoke); the original hub discs share their tyre's patch.
    for (Wheel& w : m.wheels)
    {
        if ((w.spins && !w.smoke) || w.mesh.indexCount == 0) continue;
        float x0 = 1e9f, x1 = -1e9f;
        for (uint32_t i = 0; i < w.mesh.indexCount; ++i)
        {
            const float x = vertices_[indices_[w.mesh.indexStart + i]].pos.x;
            x0 = std::min(x0, x);
            x1 = std::max(x1, x);
        }
        if (x1 - x0 > 0.1f && x1 - x0 < 1.2f)
        {
            w.treadCentre = 0.5f * (x0 + x1);
            w.treadWidth = x1 - x0;
        }
    }
}

bool ScreamerScene::OpenSceneryLog(const std::wstring& file)
{
    std::FILE* log = nullptr;
    if (_wfopen_s(&log, file.c_str(), L"w") != 0 || !log) return false;
    sceneryLog_.reset(log);
    std::fputs("mode,seconds,kind,slot,enabled,frame,x,y,z\n", log);
    return true;
}

void ScreamerScene::TraceScenery(const char* mode) const
{
    std::FILE* log = sceneryLog_.get();
    if (!log) return;
    // Log the draw state after the camera cut. Enabled means eligible for drawing,
    // before frustum culling and occlusion. Surface rows describe the animation
    // clock alone, since each material may be shared by several meshes.
    for (const auto& entry : flipbooks_)
    {
        const auto& table = entry.second;
        std::fprintf(log, "%s,%.6f,surface,%u,,%u,,,\n", mode, scenerySeconds_, table.row,
                     FlipbookFrameAt(table.count, scenerySeconds_));
    }
    for (size_t i = 0; i < scenery_.size() + sceneryPoses_.size(); ++i)
    {
        const bool moving = i < scenery_.size();
        const size_t slot = moving ? i : i - scenery_.size();
        const DrawItem& draw = draws_[sceneryDrawStart_ + i];
        const bool enabled = draw.mesh.indexCount && !(draw.flags & kDrawHidden);
        // Keep the source key in the log alongside the interpolated world position.
        const double frame = moving ? 0.0 : S1PoseFrameAt(sceneryPoses_[slot].frames.size(), scenerySeconds_);
        std::fprintf(log, "%s,%.6f,%s,%zu,%d,%zu,%.4f,%.4f,%.4f\n", mode, scenerySeconds_,
                     moving ? "path" : "pose", slot, int(enabled), size_t(std::max(0.0, frame)),
                     draw.world._41, draw.world._42, draw.world._43);
    }
}

// Only once packs and collisions are final. The repaired corners belong
// to the drawn mesh, not to the clearance tests along the racing lines.
void ScreamerScene::ClosePortalCorners()
{
    if (surfaces_.game != 2) return;
    if (const auto joins = s2portal::CloseCorners(vertices_, indices_, track_))
        LogInfo("S2 portal corners closed: %zu", joins);
}

// Called once after choosing the vegetation renderer. Keep the original track
// indices for contacts, surface queries and props. Only the draw uses this copy.
bool ScreamerScene::UseLowDetail()
{
    if (!lowLayout_.indices || !track_.indexCount || !draws_.empty() ||
        size_t(track_.indexStart) + lowLayout_.indices > indices_.size() ||
        indices_.size() + track_.indexCount > UINT32_MAX) return false;

    const size_t start = indices_.size();
    indices_.reserve(start + track_.indexCount);
    uint32_t first = 0;
    auto keep = [&](uint32_t end) {
        while (first < end) indices_.push_back(indices_[track_.indexStart + first++]);
    };
    for (const auto& span : lowLayout_.omitted)
    {
        keep(std::min(span.first, track_.indexCount));
        first = span.first + span.count;
    }
    keep(track_.indexCount);
    lowTrack_ = {uint32_t(start), uint32_t(indices_.size() - start)};

    auto& plants = vegetation_.instances;
    for (const auto& e : lowLayout_.extra)
    {
        const XMMATRIX placement = XMMatrixRotationY(e.yaw) * XMMatrixTranslation(e.x, e.y, e.z);
        if (e.plant && e.plant <= plants.size())
        {
            VegetationInstance copy = plants[e.plant - 1];
            XMStoreFloat3(&copy.pos, XMVector3TransformCoord(XMLoadFloat3(&copy.pos), placement));
            const float angle = std::atan2(copy.sinYaw, copy.cosYaw) - e.yaw;
            copy.cosYaw = std::cos(angle);
            copy.sinYaw = std::sin(angle);
            plants.push_back(copy);
        }
        else
        {
            DrawItem item;
            item.mesh = {track_.indexStart + e.span.first, e.span.count};
            XMStoreFloat4x4(&item.world, placement);
            item.prevWorld = item.world;
            item.tint = {1, 1, 1, 1};
            lowExtras_.push_back(item);
        }
    }
    if (!plants.empty())
        for (auto it = lowLayout_.plants.rbegin(); it != lowLayout_.plants.rend(); ++it)
            plants.erase(plants.begin() + *it);
    LogInfo("S1 LOW scenery: %u of %u track triangles, %zu plants, %zu additional placements",
            lowTrack_.indexCount / 3, track_.indexCount / 3, plants.size(), lowLayout_.extra.size());
    return true;
}

void ScreamerScene::UpdateScenery(double t)
{
    const double seconds = scenerySeconds_ < 0.0 ? t : scenerySeconds_;
    const XMVECTOR up = XMVectorSet(0, 1, 0, 0);
    for (size_t i = 0; i < scenery_.size(); ++i)
    {
        const auto& object = scenery_[i];
        DrawItem& draw = draws_[sceneryDrawStart_ + i];
        XMFLOAT3 position, tangent;
        if (!SampleS1Scenery(object, seconds, position, tangent))
        {
            draw.mesh.indexCount = 0;
            continue;
        }
        // The models face local -Z. Keep their up axis vertical through turns.
        const XMVECTOR back = XMVectorNegate(XMLoadFloat3(&tangent));
        XMStoreFloat4x4(&draw.world, FrameMatrix(XMVector3Cross(up, back), up, back, XMLoadFloat3(&position)));
        draw.mesh.indexCount = object.indexCount;
    }
    for (size_t i = 0; i < sceneryPoses_.size(); ++i)
    {
        const auto& block = sceneryPoses_[i];
        DrawItem& draw = draws_[sceneryDrawStart_ + scenery_.size() + i];
        draw.mesh.indexCount = SampleS1Pose(block, seconds, draw.world, originalAnim_) ? block.indexCount : 0;
    }
}

void ScreamerScene::RefreshSceneryVisibility()
{
    if ((scenery_.empty() && sceneryPoses_.empty()) || draws_.empty()) return;
    const XMVECTOR eye = XMLoadFloat3(&camera_.eye);
    const XMVECTOR view = XMVector3Normalize(XMLoadFloat3(&camera_.target) - eye);
    for (size_t i = 0; i < scenery_.size() + sceneryPoses_.size(); ++i)
    {
        DrawItem& draw = draws_[sceneryDrawStart_ + i];
        const XMVECTOR centre = XMLoadFloat4x4(&draw.world).r[3];
        const float depth = XMVectorGetX(XMVector3Dot(centre - eye, view));
        draw.flags = debugCarsOnly_ || !s1detail::ShowsScenery(sceneryDetail_, depth) ? kDrawHidden : 0u;
    }
}

void ScreamerScene::Update(double t, CameraMode cameraMode)
{
    // Never split an impact tick at a presentation boundary. Match inputs,
    // attribution and debris are advanced on the same 120 Hz clock.
    if (onMatchContacts) t = std::floor(t * 120.0 + 1e-6) / 120.0;
    const size_t cars = cars_.size();
    if (draws_.empty())
    {
        DrawItem track;
        track.mesh = track_;
        XMStoreFloat4x4(&track.world, XMMatrixIdentity());
        track.prevWorld = track.world;
        track.tint = XMFLOAT4(1, 1, 1, 1);
        draws_.push_back(track);
        draws_.back().flags = kDrawGroundRelief;
        if (lowTrack_.indexCount) draws_.back().mesh = lowTrack_;
        for (size_t k = 0; k < cars; ++k)
        {
            const CarModel& m = models_[k % models_.size()];
            carDrawStart_.push_back(draws_.size());
            DrawItem body = track;
            body.mesh = m.body;
            body.reflect = 1.0f; // clear-coated paint (ray-traced reflections)
            body.cabin = m.cabin;
            // Check the actual paint after roster changes. An HD scenery pack
            // alone is insufficient for a car whose body tiles are absent.
            const auto hd = [&](uint32_t id) {
                const uint32_t pattern = vertices_[id].pattern;
                const uint32_t material = (pattern >> 16) & kHdMaterialMask;
                return (pattern & 255u) == kPatternAtlas && material && material <= hd_.materials;
            };
            const size_t start = m.body.indexStart, end = start + m.body.indexCount;
            const bool hdBody = !hd_.rgba.empty() && end <= indices_.size() &&
                                std::any_of(indices_.begin() + start, indices_.begin() + end, hd);
            const size_t owner = OriginalModel(k);
            const CockpitModel* cabin = cockpits_.Model(owner);
            const bool fitted = cabin && cockpits_.Count() == s1car::kModels;
            const char* skip = carFinish::SkipReason(carFinish_, m, hdBody, fitted);
            const bool finish = !skip;
            if (finish)
            {
                // Both lenses share one folded model-space coordinate system. The w component
                // stays positive because negative w is the cockpit's instrument lighting.
                const LampSpot& a = m.heads.front();
                const LampSpot& b = m.heads.back();
                body.extra = XMFLOAT4(carFinish::kFinishShell - std::max(a.size, b.size),
                                      (std::abs(a.pos.x) + std::abs(b.pos.x)) * 0.5f,
                                      (a.pos.z + b.pos.z) * 0.5f, (a.pos.y + b.pos.y) * 0.5f);
            }
            draws_.push_back(body);
            for (const Wheel& w : m.wheels)
            {
                DrawItem wheel = track;
                wheel.mesh = w.mesh;
                // Original wheel artwork stays untouched on body-only repairs.
                if (carFinish::FinishWheels(finish, m) && !w.smoke)
                    wheel.extra = XMFLOAT4(w.spins ? carFinish::kFinishHub : carFinish::kFinishTyre,
                                           w.radius, w.treadCentre, w.treadWidth);
                draws_.push_back(wheel);
            }
            if (m.lamps.indexCount > 0)
            {
                DrawItem lamps = track;
                lamps.mesh = m.lamps;
                lamps.reflect = body.reflect; // drawn over the body: same coat
                const uint32_t offBase = rearLamp::PairedBase(m.lamps, m.body, vertices_, indices_);
                if (offBase != UINT32_MAX) lamps.extra = XMFLOAT4(rearLamp::kPanel, float(offBase), 0.0f, 0.0f);
                draws_.push_back(lamps);
            }
            // Glass, then the cockpit parts (placed by UpdateCockpits).
            DrawItem glass = body;
            glass.mesh = m.glass;
            glass.flags = kDrawCarGlass;
            glass.extra = XMFLOAT4(float(OriginalModel(k)), -1.0f, 0.0f, 0.0f);
            glassDraw_.push_back(draws_.size());
            draws_.push_back(glass);
            const auto manual = manualInteriors_.find(owner);
            if (m.alternate && manual != manualInteriors_.end())
                AppendCockpitDraws(manual->second, body, draws_);
            else if (cabin) AppendCockpitDraws(*cabin, body, draws_);
            else if (m.drivingView.valid) AppendCockpitDraws(m.drivingView, body, draws_);
            if (logLamps_)
            {
                const auto roles = [&](float role) {
                    return size_t(std::count_if(draws_.begin() + carDrawStart_[k], draws_.end(),
                                               [role](const DrawItem& d) { return d.extra.x == role; }));
                };
                LogInfo("Car finish: model=%zu slot=%zu paint=%s status=%s cabin=%zu steering=%zu tyres=%zu hubs=%zu",
                        owner, k, m.alternate ? "alternate" : "base", skip ? skip : "active",
                        roles(carFinish::kFinishCabin), roles(carFinish::kFinishWheel),
                        roles(carFinish::kFinishTyre), roles(carFinish::kFinishHub));
            }
        }
        carDrawsEnd_ = draws_.size();
        if (ghostModel_ >= 0 && size_t(ghostModel_) < models_.size())
        {
            // The time trial's ghost (src/Ghost.*): body, wheels, glass of its model, in the order
            // of CarPoseDraws; tint.w < 0 = dithered coverage (Scene.hlsl), never ray traced.
            const XMFLOAT4 tint = ghostStyle_ == GhostStyle::S1Attack ? XMFLOAT4(1, 1, 1, 1)
                                                                     : XMFLOAT4(0.82f, 0.92f, 1.12f, -0.45f);
            auto append = [&](std::vector<DrawItem>& out, size_t model, MeshRange paint) {
                const CarModel& m = models_[model];
                DrawItem body = track;
                body.mesh = paint.indexCount ? paint : m.body;
                body.cabin = m.cabin;
                body.tint = tint;
                body.flags = kDrawHidden | kDrawGhost;
                out.push_back(body);
                for (const Wheel& w : m.wheels)
                {
                    DrawItem wheel = body;
                    wheel.mesh = w.mesh;
                    wheel.cabin = XMFLOAT4(0, 0, 0, 0);
                    out.push_back(wheel);
                }
                DrawItem glass = body;
                glass.mesh = m.glass;
                glass.flags |= kDrawCarGlass;
                glass.extra = XMFLOAT4(float(model), -1.0f, 0.0f, 0.0f);
                out.push_back(glass);
            };
            ghostDrawStart_ = draws_.size();
            append(draws_, size_t(ghostModel_), ghostBody_);
            ghostDrawCount_ = draws_.size() - ghostDrawStart_;
            if (ghostStyle_ == GhostStyle::S1Attack)
            {
                // The solo player's selected model occupies slot zero. Reserve
                // enough hidden slots even if the kept model has fewer wheels.
                append(playerGhost_, 0, {});
                if (playerGhost_.size() > ghostDrawCount_)
                    draws_.insert(draws_.end(), playerGhost_.begin() + ghostDrawCount_, playerGhost_.end());
            }
        }
        // Knock-over props (classic races, ScreamerKnockProps.cpp): each its own draw, turned
        // about its base as it falls.
        knockDrawStart_ = draws_.size();
        for (size_t i = 0; i < knock_.Count(); ++i)
        {
            DrawItem prop = track;
            prop.mesh = knock_.Get(i).mesh;
            prop.flags = 0;
            draws_.push_back(prop);
        }
        knockDrawn_ = knock_.Count() > 0;
        // A replacement track pack or a cars-only scene drops this track's objects.
        if (!track_.indexCount || track_.indexStart != sceneryTrackStart_)
        {
            scenery_.clear();
            sceneryPoses_.clear();
        }
        if (!debugCarsOnly_ && obstaclePreview_.indexCount && track_.indexCount && track_.indexStart == sceneryTrackStart_)
        {
            DrawItem obstacles = track;
            obstacles.mesh = obstaclePreview_;
            draws_.push_back(obstacles);
        }
        sceneryDrawStart_ = draws_.size();
        auto movingDraw = [&](const auto& object) {
            DrawItem moving = track;
            moving.mesh = {object.indexStart, object.indexCount};
            draws_.push_back(moving);
        };
        for (const auto& object : scenery_) movingDraw(object);
        for (const auto& block : sceneryPoses_) movingDraw(block);
        draws_.insert(draws_.end(), lowExtras_.begin(), lowExtras_.end());
        cockpitAnim_.assign(cars, CockpitAnim{});
    }
    for (auto& d : draws_)
    {
        d.prevWorld = d.world;
        d.prevWheelShift = d.wheelShift;
    }

    // Fixed-step simulation up to t (re-simulated from the start if time goes back).
    contacts_.clear(); // Contacts() reports this update's
    mirrorContacts_.clear();
    if (replay_) ApplyReplay(t); // Screamer 1's replay (S1-072 increment 6): the recording instead of the simulation
    else
    {
        if (simTime_ < 0.0 || t < simTime_ - 1e-6) ResetSimulation();
        while (simTime_ < t - (onMatchContacts ? 0.5 * kStep : 1e-9))
        {
            const float dt = onMatchContacts ? kStep : static_cast<float>(std::min<double>(kStep, t - simTime_));
            Advance(dt); // player / network cars (onStep), AI step and contacts in substeps (ScreamerCollision.cpp)
            if (onMatchContacts) simTime_ = std::round(simTime_ * 120.0) / 120.0;
        }
    }
    ++physicsFrames_;
    if (knockDrawn_)
        for (size_t i = 0; i < knock_.Count() && knockDrawStart_ + i < draws_.size(); ++i)
            XMStoreFloat4x4(&draws_[knockDrawStart_ + i].world, knock_.World(i));

    const XMVECTOR worldUp = XMVectorSet(0, 1, 0, 0);
    const XMMATRIX face = carFacing_ < 0.0f ? XMMatrixRotationY(XM_PI) : XMMatrixIdentity();
    emitters_.clear();
    tyres_.clear();
    thrusters_.clear();
    carVel_.resize(cars);
    for (size_t k = 0; k < cars; ++k)
    {
        const CarState& c = cars_[k];
        const CarModel& m = models_[k % models_.size()];

        // Chassis: placed by the simulation (racing line + lateral offset, heading turned by
        // the slip angle and contact yaw, on the road surface under the wheels), or by the
        // driver of a player / network car (axes from its orientation, src/Race.cpp).
        const XMVECTOR fwd = XMLoadFloat3(&c.fwd);
        const XMVECTOR pos = XMLoadFloat3(&c.pos);
        const XMMATRIX chassis = FrameMatrix(XMLoadFloat3(&c.right), XMLoadFloat3(&c.up), fwd, pos);
        if (!c.external) XMStoreFloat4(&cars_[k].rot, XMQuaternionRotationMatrix(chassis)); // for the network
        XMStoreFloat3(&carPositions_[k], pos);
        // Velocity (effects: thruster flame, tyre contacts): along the racing line plus the
        // sideways velocity contacts gave it, or the driver's own (player / network cars).
        XMVECTOR carVel = XMLoadFloat3(&c.extVel);
        if (!c.external)
        {
            const PathFrame f = SamplePath(paths_[c.path], c.s);
            carVel = XMVectorScale(XMLoadFloat3(&f.fwd), c.v) + XMVectorScale(XMLoadFloat3(&c.right), c.latVel);
        }
        XMStoreFloat3(&carVel_[k], carVel);

        // Body: roll about the travel axis and pitch about the axle, around the pivot.
        size_t d = carDrawStart_[k];
        XMStoreFloat4x4(&draws_[d++].world, BodyLocal(k) * chassis); // on its springs
        {
            // Body check: the pivot point as drawn against the chassis frame's.
            const XMVECTOR pivot = XMVectorSet(0.0f, kPivotHeight, 0.0f, 1.0f);
            const float off = XMVectorGetX(XMVector3Length(
                XMVector3TransformCoord(pivot, XMLoadFloat4x4(&draws_[d - 1].world)) -
                XMVector3TransformCoord(pivot, face * XMMatrixTranslation(0.0f, RestHeave(k), 0.0f) * chassis)));
            BodyCheck& bc = bodyCheck_;
            ++bc.samples;
            bc.sumM += off;
            if (off > kBodyCheckLimit) ++bc.over;
            if (off > bc.maxM) bc.maxM = off, bc.car = k, bc.at = t;
        }
        if (m.lampKind == 5 && m.lamps.indexCount > 0)
        {
            ThrusterState th;
            th.car = static_cast<uint32_t>(k);
            th.lamps = m.lamps;
            th.world = draws_[d - 1].world;
            XMStoreFloat3(&th.velocity, carVel);
            th.throttle = c.throttle;
            thrusters_.push_back(th);
        }

        for (const Wheel& w : m.wheels)
        {
            const float spin = !w.spins ? 0.0f : (w.front ? c.spinFront : c.spinRear);
            const XMMATRIX steer = XMMatrixRotationY(w.front ? c.steer : 0.0f);
            const XMMATRIX wm = XMMatrixRotationX(spin) * steer *
                                XMMatrixTranslation(w.offset.x, WheelHeight(k, size_t(&w - m.wheels.data())), w.offset.z) *
                                face * chassis; // centre height on the road (ScreamerSuspension.cpp)
            draws_[d].wheelShift = {};
            XMStoreFloat4x4(&draws_[d++].world, wm);
            wheelArch::Apply(draws_[d - 1], draws_[carDrawStart_[k]].world, m, w);

            // Contact patch of each tyre (the hub discs share it): sliding velocity of the tread
            // from the drift angle, wheelspin and hard braking (effects: smoke, skid marks).
            if (!w.spins || w.smoke)
            {
                // Axes of the chassis itself (also right for cars placed from outside the AI).
                const XMVECTOR axRight = chassis.r[0], axUp = chassis.r[1], axFwd = chassis.r[2];
                TyreContact tc;
                tc.car = static_cast<uint32_t>(k);
                tc.wheel = static_cast<uint32_t>(&w - m.wheels.data());
                tc.front = w.front;
                // Centre of the tread on the road (the wheel centre is the part's pivot, near a
                // sidewall), turned with the steering like the tyre itself.
                const XMVECTOR tread = XMVector3TransformCoord(XMVectorSet(w.treadCentre, 0.0f, 0.0f, 1.0f), steer);
                // At the bottom of the tyre (physics round 2: 0 on a flat road, up on a kerb), so smoke
                // and skid marks stay under the tyre.
                const float bottom = TyreContactHeight(k, size_t(&w - m.wheels.data()));
                XMStoreFloat3(&tc.position,
                              XMVector3TransformCoord(XMVectorSet(w.offset.x + XMVectorGetX(tread), bottom,
                                                                  w.offset.z + XMVectorGetZ(tread), 1.0f),
                                                      face * chassis));
                XMStoreFloat3(&tc.normal, axUp);
                const float st = w.front ? c.steer : 0.0f;
                const XMVECTOR heading = XMVectorScale(axFwd, std::cos(st)) + XMVectorScale(axRight, std::sin(st));
                XMStoreFloat3(&tc.heading, heading);
                XMStoreFloat3(&tc.velocity, carVel);
                // Rear: the drift angle itself; front: what the counter-steer leaves of it.
                // Arena steering is already relative to the body, with no course to follow.
                const float alpha = w.front ? c.slip + c.steer -
                    (onMatchContacts ? 0.f : std::atan(m.wheelbase * Curvature(paths_[c.path], c.s))) : c.slip;
                const XMVECTOR side = XMVector3Normalize(XMVector3Cross(axUp, heading));
                XMVECTOR slide = XMVectorScale(side, -c.v * std::sin(Clamp(alpha, -0.6f, 0.6f)));
                if (!w.front) slide -= XMVectorScale(heading, c.wheelspin * w.radius); // tread spins backwards
                const float lock = c.v > 20.0f ? Clamp((-c.aLong - 16.0f) / 6.0f, 0.0f, 1.0f) * 0.12f : 0.0f;
                slide += XMVectorScale(heading, c.v * lock); // locked tread slides forward
                if (!c.external) slide += XMVectorScale(axRight, c.latVel); // pushed sideways by a contact: scrub
                XMStoreFloat3(&tc.slip, slide);
                tc.width = w.treadWidth > 0.0f ? w.treadWidth : (w.front ? 0.45f : 0.52f);
                tc.radius = w.radius;
                tyres_.push_back(tc);
            }
        }
        PresentWheels(&draws_[carDrawStart_[k]], k % models_.size(), firstUpdate_);
    }

    // Lamps: drawn over the body (same transform) while lit; brake lights also as dim tail
    // lights while the headlights are on. Emissive draw (Scene.hlsl): tint.w - 1 = emissive
    // strength, tint.x = coverage (the tail lights fade in with the headlights at dusk).
    for (size_t k = 0; k < cars; ++k)
    {
        const CarModel& m = models_[k % models_.size()];
        CarState& car = cars_[k];
        car.inTunnel = tunnels_.Inside(car.pos, car.fwd, m.halfL,
                                       [&](const XMFLOAT3& p) { return world_.CoveredRoad(p); });
        if (m.lamps.indexCount == 0) continue;
        const float running = car.RunningLights(std::clamp(lampsOn_, 0.0f, 1.0f));
        const size_t d = carDrawStart_[k] + 1 + m.wheels.size();
        draws_[d].world = draws_[carDrawStart_[k]].world;
        rearLamp::SetLevels(draws_[d], m.lamps.indexCount, m.lampKind == 5, car.thrust && !hideThrusterLamps_,
                            car.braking, running, tailLevel_);
    }
    UpdateDamage(t); // car damage: contacts -> dents, broken parts, debris, smoke (ScreamerDamage.cpp)
    // Sample the physical shell and wheels together, before either draw is fitted to a seam.
    if (!traceDisplayWheels_) TraceFrame();
    FitOpponentWheels();
    FitClassicPlayerWheels();
    UpdateEnvDamage(t); // environment damage: marks, wall patches, trampled grass (ScreamerEnvDamage.cpp)

    UpdateCockpits(t, cameraMode); // needles, wipers, head (the interior camera uses it), draws
    MarkCameraCar(cameraMode);     // post-processing: the motion blur keeps the camera's car crisp
    UpdateScenery(t);

    if (firstUpdate_)
    {
        for (auto& d : draws_) d.prevWorld = d.world;
        firstUpdate_ = false;
    }

    UpdateLamps(); // car lamps in world space (lighting / weather)

    if (debugCarsOnly_) draws_[0].mesh.indexCount = 0; // inspection: cars against the sky

    // Telemetry of the followed car (the camera car).
    const size_t follow = std::min<size_t>(followCar_, cars - 1);
    {
        const CarState& c = cars_[follow];
        const float kmh = c.v * kKmhPerMs;
        static const float kGearTop[] = {75.0f, 120.0f, 165.0f, 210.0f, 255.0f, 1000.0f};
        int gear = 0;
        while (gear < 5 && kmh > kGearTop[gear]) ++gear;
        const float lo = gear == 0 ? 0.0f : kGearTop[gear - 1] * 0.75f;
        const float hi = gear == 5 ? 320.0f : kGearTop[gear];
        telemetry_.speedKmh = kmh;
        telemetry_.gear = gear + 1;
        telemetry_.rpm01 = Clamp((kmh - lo) / std::max(1.0f, hi - lo), 0.0f, 1.0f);
        if (onTelemetry) onTelemetry(follow, telemetry_);
        const float len0 = paths_[c.path].length;
        const int lap = static_cast<int>(c.s / len0) + 1;
        if (lap != lastLap_ && !replay_)
        {
            const float lapTime = static_cast<float>(simTime_) - lapStart_;
            if (telemetry_.bestLap <= 0.0f || lapTime < telemetry_.bestLap) telemetry_.bestLap = lapTime;
            LogInfo("Lap %d of the followed car: %.2f s (race time %.2f s)", lastLap_, lapTime, simTime_);
            LogLapContacts();
            lapStart_ = static_cast<float>(simTime_);
            lastLap_ = lap;
        }
        telemetry_.lap = std::min(lap, telemetry_.laps);
        telemetry_.lapTime = static_cast<float>(simTime_) - lapStart_;
        telemetry_.totalTime = static_cast<float>(simTime_);
        telemetry_.progress = std::fmod(c.s, len0) / len0;
        const float mine = c.s / len0;
        int position = 1;
        for (size_t k = 0; k < cars; ++k)
        {
            if (k == follow) continue;
            const float other = cars_[k].s / paths_[cars_[k].path].length;
            // Level (the grid, before anyone has moved): the grid's order, the lower slot ahead (S1-072 increment 4b:
            // Screamer 1's NORMAL GAME player starts behind the opponents, place 10; a player on the pole stays first).
            if (other > mine || (other == mine && k < follow)) ++position;
        }
        telemetry_.position = position;
    }

    // Camera follows the followed car on its racing line.
    const Path& p0 = paths_[cars_[follow].path];
    const float s = cars_[follow].s;
    const PathFrame cf = SamplePath(p0, s);
    const XMVECTOR carPos = XMLoadFloat3(&carPositions_[follow]);
    camera_.fovY = 62.0f * 3.14159265f / 180.0f;
    camera_.up = XMFLOAT3(0.0f, 1.0f, 0.0f);
    if (cameraMode == CameraMode::Chase)
    {
        const PathFrame back = SamplePath(p0, s - 9.0f);
        XMStoreFloat3(&camera_.eye, XMLoadFloat3(&back.pos) + XMVectorScale(worldUp, 2.6f));
        XMStoreFloat3(&camera_.target,
                      carPos + XMVectorScale(XMLoadFloat3(&cf.fwdFlat), 6.0f) + XMVectorScale(worldUp, 1.0f));
        if (Replaying() && surfaces_.game == 2 && !networkRace_)
        {
            // Replay poses can be off the racing line. Reconstruct the
            // chase view from this frame alone, including after a seek.
            const auto& c = cars_[follow];
            const auto flat = XMVectorSetY(XMLoadFloat3(&c.fwd), 0.0f);
            if (XMVectorGetX(XMVector3LengthSq(flat)) > 1e-6f)
            {
                const auto dir = XMVector3Normalize(flat);
                const float distance = s2chase::Distance(CarBox(follow), c.pos);
                XMStoreFloat3(&camera_.eye, carPos - dir * distance + worldUp * s2chase::kEyeHeight);
                XMStoreFloat3(&camera_.target, carPos + dir * s2chase::kLookAhead + worldUp * s2chase::kAimHeight);
                float ground;
                if (world_.SurfaceHeight(camera_.eye.x, camera_.eye.z, c.pos.y, ground))
                    camera_.eye.y = std::max(camera_.eye.y, ground + 1.2f);
            }
        }
        if (speedFovDeg_ > 0.0f)
        {
            // Post-processing (--speed-fov): a slightly wider view at speed, 100 -> 300 km/h, eased
            // over about half a second (no jump on a contact).
            const float kmh = cars_[follow].v * kKmhPerMs;
            const float x = Clamp((kmh - 100.0f) / 200.0f, 0.0f, 1.0f);
            const float target = x * x * (3.0f - 2.0f * x);
            const double dt = speedFovTime_ < 0.0 || t < speedFovTime_ ? 0.0 : std::min(0.1, t - speedFovTime_);
            speedFovShare_ = speedFovTime_ < 0.0 || t < speedFovTime_
                                 ? target
                                 : speedFovShare_ + (target - speedFovShare_) * std::min(1.0f, float(dt) * 2.0f);
            speedFovTime_ = t;
            camera_.fovY += speedFovDeg_ * speedFovShare_ * 3.14159265f / 180.0f;
        }
    }
    else if (cameraMode == CameraMode::Orbit)
    {
        // Circle the car at close range.
        const float a = static_cast<float>(t) * orbitSpeed_;
        const XMVECTOR offset = XMVectorSet(std::sin(a) * orbitRadius_, orbitHeight_, std::cos(a) * orbitRadius_, 0.0f);
        XMStoreFloat3(&camera_.eye, carPos + offset);
        // A low orbit on a bank or a slope would look from under the road (cars seem to float):
        // keep the eye 0.3 m over the road under it (the face nearest to the car's road plane
        // carried out to the eye, or that plane).
        const CarState& fc = cars_[follow];
        const float dx = camera_.eye.x - fc.pos.x, dz = camera_.eye.z - fc.pos.z;
        float ground = fc.pos.y - (fc.up.x * dx + fc.up.z * dz) / std::max(0.5f, fc.up.y);
        world_.SurfaceHeight(camera_.eye.x, camera_.eye.z, ground, ground);
        camera_.eye.y = std::max(camera_.eye.y, ground + 0.3f);
        XMStoreFloat3(&camera_.target, carPos + XMVectorScale(worldUp, std::min(0.6f, orbitHeight_)));
    }
    else if (cameraMode == CameraMode::Interior && dashboardFree_)
    {
        // The upside-down view keeps the forward picture without a dashboard.
        const auto box = CarBox(follow);
        const XMVECTOR front = XMLoadFloat3(&box.fwd);
        const XMVECTOR eye = XMLoadFloat3(&box.base) + front * box.halfL + XMLoadFloat3(&box.up) * (box.height * 0.5f);
        XMStoreFloat3(&camera_.eye, eye);
        XMStoreFloat3(&camera_.target, eye + front);
        camera_.up = box.up;
        camera_.fovY = interiorFov_;
    }
    else if (cameraMode == CameraMode::Interior)
    {
        // Driver's eye, with the head moved by the g-forces; the camera rolls with the car.
        const DrawItem& body = draws_[carDrawStart_[follow]];
        if (const CockpitModel* cm = cockpits_.Model(OriginalModel(follow)))
            camera_ = InteriorCamera(*cm, cockpitAnim_[follow], body.world, interiorFov_, cockpitView_, body.cabin);
        else if (s2Instruments_)
        {
            const auto& view = models_[follow % models_.size()].drivingView;
            camera_ = InteriorCamera(view, cockpitAnim_[follow], body.world, interiorFov_, cockpitView_, body.cabin);
        }
        else
        {
            const CarModel& model = models_[follow % models_.size()];
            camera_ = InteriorCameraFromCabin(body.cabin, body.world, interiorFov_, model.seat);
        }
    }
    else
    {
        // Trackside camera: fixed spot ahead on the racing line, follows the car.
        const float spacing = 160.0f;
        const float camS = (std::floor(s / spacing) + 1.0f) * spacing;
        const PathFrame cam = SamplePath(p0, camS);
        const XMVECTOR camRight = XMVector3Normalize(XMVector3Cross(worldUp, XMLoadFloat3(&cam.fwdFlat)));
        XMStoreFloat3(&camera_.eye,
                      XMLoadFloat3(&cam.pos) + XMVectorScale(camRight, 9.0f) + XMVectorScale(worldUp, 4.0f));
        XMStoreFloat3(&camera_.target, carPos + XMVectorScale(worldUp, 0.8f));
    }
    if (fixedCamera_)
    {
        // --camera-fix: a fixed view (a slow dolly from fixedEye_ to fixedEye2_ when it travels).
        if (fixedStart_ < 0.0 || t < fixedStart_) fixedStart_ = t;
        const float k = fixedTravel_ > 0.0f ? Clamp(float(t - fixedStart_) / fixedTravel_, 0.0f, 1.0f) : 0.0f;
        const float e = k * k * (3.0f - 2.0f * k);
        camera_.eye = XMFLOAT3(fixedEye_.x + (fixedEye2_.x - fixedEye_.x) * e, fixedEye_.y + (fixedEye2_.y - fixedEye_.y) * e,
                               fixedEye_.z + (fixedEye2_.z - fixedEye_.z) * e);
        camera_.target = fixedTarget_;
        camera_.up = XMFLOAT3(0.0f, 1.0f, 0.0f);
        camera_.fovY = 62.0f * 3.14159265f / 180.0f;
    }
    if (onMatchCamera) onMatchCamera(cameraMode);
    if (cameraPitch_ != 0.0f && cameraMode != CameraMode::Interior)
    {
        // --camera-pitch: the view direction raised about the eye (same heading and distance).
        const XMFLOAT3 e = camera_.eye, g = camera_.target;
        const float dx = g.x - e.x, dy = g.y - e.y, dz = g.z - e.z;
        const float flat = std::sqrt(dx * dx + dz * dz), len = std::sqrt(flat * flat + dy * dy);
        if (flat > 1e-3f)
        {
            const float elev = Clamp(std::atan2(dy, flat) + cameraPitch_ * 3.14159265f / 180.0f, -1.5f, 1.5f);
            const float hx = dx / flat, hz = dz / flat;
            camera_.target = XMFLOAT3(e.x + hx * std::cos(elev) * len, e.y + std::sin(elev) * len,
                                      e.z + hz * std::cos(elev) * len);
        }
    }
    if (!envView_.empty()) EnvViewCamera(t); // --env-view: parked at an environment damage test site
    RefreshSceneryVisibility();
    if (traceDisplayWheels_) TraceFrame(); // final shell and wheels for --wheel-view-trace
}

// Cockpit animation (needles, wipers, head) and draws (transforms, level of detail, glass mode).
// Near cars (and the camera car in the interior view) draw their cockpit and driver behind blended
// glass; distant ones keep the opaque glass with the shader cabin. The distance is measured from
// the previous frame's camera (this frame's interior camera needs the head animated first).
void ScreamerScene::UpdateCockpits(double t, CameraMode cameraMode)
{
    s2Instruments_ = false;
    const size_t cars = cars_.size();
    if (glassDraw_.size() != cars) return;
    const WiperTiming wipers = WiperTiming::ForRain(rain_);
    rainInfo_.rain = rain_;
    rainInfo_.wiperHalf = wipers.half;
    rainInfo_.wiperPause = wipers.pause;
    if (cockpitTime_ < 0.0 || t < cockpitTime_ - 1e-6)
        for (CockpitAnim& a : cockpitAnim_) a.started = false; // time went back: start over
    const float dt =
        cockpitTime_ < 0.0 ? 0.0f : static_cast<float>(std::min(0.1, std::max(0.0, t - cockpitTime_)));
    const double velDt = cockpitTime_ < 0.0 ? 0.0 : t - cockpitTime_;
    cockpitTime_ = t;
    if (cockpitPrevVel_.size() != cars || velDt <= 1e-6) cockpitPrevVel_ = carVel_;
    const size_t follow = std::min<size_t>(followCar_, cars - 1);
    const XMVECTOR camEye = XMLoadFloat3(&camera_.eye);
    cockpitLight_ = CockpitLight{};
    for (size_t k = 0; k < cars; ++k)
    {
        const CarState& c = cars_[k];
        const size_t model = OriginalModel(k);
        const DrawItem& body = draws_[carDrawStart_[k]];
        CockpitInput in;
        in.alternate = models_[k % models_.size()].alternate && manualInteriors_.count(model) != 0;
        in.inTunnel = c.inTunnel;
        in.instruments = c.RunningLights(lampsOn_); // the dash lights come on with the headlights (lighting-weather)
        in.body = body.world;
        in.dt = dt;
        in.speed = c.v;
        in.kmh = c.v * kKmhPerMs;
        in.aLong = c.aLong;
        // Lateral acceleration felt in the car, + = towards the right (as Step's road-plane aLat): the
        // change of the car's velocity across the chassis since the last update, plus gravity's
        // share on a banked road; contacts and player cars included (feat/physics' motion).
        {
            const XMVECTOR dv = XMLoadFloat3(&carVel_[k]) - XMLoadFloat3(&cockpitPrevVel_[k]);
            const float across = velDt > 1e-6 ? XMVectorGetX(XMVector3Dot(dv, XMLoadFloat3(&c.right))) / float(velDt) : 0.0f;
            in.aLat = Clamp(across + 9.81f * c.right.y, -40.0f, 40.0f);
            cockpitPrevVel_[k] = carVel_[k];
        }
        in.steer = c.steer;
        in.phase = 0.37f * float(k);
        const CockpitModel* cm = cockpits_.Model(model);
        if (cm && onCockpit && !replay_) onCockpit(k, in);
        if (cm) AnimateCockpit(*cm, cockpitAnim_[k], in, wipers);
        const bool interior = cameraMode == CameraMode::Interior && k == follow;
        const float dist = XMVectorGetX(XMVector3Length(XMLoadFloat3(&carPositions_[k]) - camEye));
        const bool isNear = interior || dist < cockpitLodDistance_;
        DrawItem& glass = draws_[glassDraw_[k]];
        glass.world = body.world;
        // The glass pass has its own Fresnel term. Reuse the paint slot
        // only for the camera car with the fitted HD interior.
        glass.reflect = interior && cm && carFinish::FinishShell(body.extra.x)
                            ? carFinish::kFinishInnerGlass : body.reflect;
        // See-through glass when the cockpit is drawn behind it, and always from inside.
        glass.flags = kDrawCarGlass | ((cm && isNear) || interior ? kDrawGlassOverlay : 0u);
        const CockpitAnim& a = cockpitAnim_[k];
        glass.extra = XMFLOAT4(float(model), cm ? a.wiperTime : -1.0f, a.flow,
                               std::min(1.0f, std::max(0.0f, (c.v - 8.0f) / 50.0f)));
        const auto& selected = models_[k % models_.size()];
        const auto& view = selected.drivingView;
        if (!cm && view.valid)
        {
            const bool show = interior && !dashboardFree_;
            const bool exterior = !interior && isNear && glass.mesh.indexCount;
            if (exterior) glass.flags |= kDrawGlassOverlay;
            // Only the bonnet projects past the scuttle. Keep the tyres and
            // lamps out of the primary view, still present for reflections.
            s2view::ShowBonnet(draws_[carDrawStart_[k]], show, selected.cowlZ);
            if (show) glass.reflect = carFinish::kS2InnerGlass;
            for (size_t j = carDrawStart_[k] + 1; j < glassDraw_[k]; ++j)
            {
                if (show) draws_[j].flags |= kDrawNoRaster;
                else draws_[j].flags &= ~uint32_t(kDrawNoRaster);
            }
            auto* parts = &draws_[glassDraw_[k] + 1];
            if (show || exterior)
            {
                AnimateCockpit(view, cockpitAnim_[k], in, wipers);
                PlaceCockpitDraws(view, cockpitAnim_[k], in, parts, true, show, show);
                if (show)
                {
                    s2Instruments_ = true;
                    cockpitLight_ = CockpitDashLight(view, in.body, in.instruments);
                    cockpitLightCar_ = static_cast<uint32_t>(k);
                }
            }
            else
            {
                cockpitAnim_[k].started = false;
                for (size_t j = 0; j < view.parts.size(); ++j) parts[j].flags = kDrawHidden;
            }
            continue;
        }
        if (!cm) continue;
        PlaceCockpitDraws(*cm, cockpitAnim_[k], in, &draws_[glassDraw_[k] + 1], isNear, dist < 120.0f || interior,
                          interior);
        if (interior)
        {
            // One local light at most: the camera car's instrument light (EnvironmentFrame appends it).
            cockpitLight_ = CockpitDashLight(*cm, in.body, in.instruments);
            cockpitLightCar_ = static_cast<uint32_t>(k);
        }
        if (k == follow)
        {
            CockpitDebug& d = cockpitDebug_;
            d.hasCockpit = true;
            d.time = static_cast<float>(t);
            d.kmh = in.kmh;
            d.rpm = a.rpm;
            d.gear = a.gear;
            d.steer = c.steer;
            d.wheel = a.wheelAngle;
            d.needleSpeed = a.speedAngle;
            d.needleRpm = a.rpmAngle;
            d.wiper = a.wiperAngle * cm->wiperSweep;
            d.wiperMode = wipers.mode;
            d.head = a.head;
            d.ikError = a.ikError;
            d.instruments = in.instruments;
            d.lampsLit = a.lampsLit;
        }
    }
}

// Post-processing (feat/postfx): the camera's own car in the chase, interior and orbit views gets
// kDrawCameraCar on all its draws (body, wheels, lamps, glass, cockpit and driver), every other car
// none; the renderer's camera-car mask keeps it crisp under the motion blur. After UpdateCockpits,
// which rewrites the glass and cockpit flags.
void ScreamerScene::MarkCameraCar(CameraMode cameraMode)
{
    const size_t cars = carDrawStart_.size();
    if (cars == 0) return;
    const bool own = cameraMode == CameraMode::Chase || cameraMode == CameraMode::Interior || cameraMode == CameraMode::Orbit;
    const size_t follow = std::min<size_t>(followCar_, cars - 1);
    size_t marked = 0;
    for (size_t k = 0; k < cars; ++k)
    {
        const size_t end = std::min(k + 1 < cars ? carDrawStart_[k + 1] : carDrawsEnd_, draws_.size());
        for (size_t d = carDrawStart_[k]; d < end; ++d)
        {
            if (own && k == follow)
            {
                draws_[d].flags |= kDrawCameraCar;
                ++marked;
            }
            else
                draws_[d].flags &= ~uint32_t(kDrawCameraCar);
        }
    }
    const int state = own ? static_cast<int>(follow) : -1;
    if (state != cameraCarLogged_)
    {
        if (own) LogInfo("Post: camera car %zu, %zu draws kept crisp by the motion blur", follow, marked);
        else LogInfo("Post: no camera car (trackside view): every car blurs with its motion");
        cameraCarLogged_ = state;
    }
}

// Cockpits, drivers and wipers (tools/cockpit3d.py): file, or <track>_cockpit.bin when empty. Call
// after Load and before the first Update (the draws are made there).
bool ScreamerScene::LoadCockpits(const std::wstring& file, const std::wstring& path)
{
    std::wstring cp = file;
    if (cp.empty())
    {
        const size_t dot = path.find_last_of(L'.');
        cp = (dot == std::wstring::npos ? path : path.substr(0, dot)) + L"_cockpit.bin";
    }
    if (!draws_.empty()) return false; // too late: the draws exist
    cockpitStart_ = vertices_.size();
    for (auto& m : models_) m.drivingView = {};
    if (cockpits_.Load(cp, vertices_, indices_, atlas_, atlasW_, atlasH_))
    {
        cockpitVertices_ = vertices_.size() - cockpitStart_;
        // Cockpits and wiper constants stay in file order. A ten-car grid
        // can use the same body many times, including beyond the wiper table.
        for (size_t m = 0; m < std::min<size_t>(cockpits_.Count(), RainInfo::kMaxModels); ++m)
        {
            const CockpitModel* c = cockpits_.Model(m);
            if (!c) continue;
            XMFLOAT4* w = rainInfo_.wipers + m * 4;
            w[0] = XMFLOAT4(c->wiperPivotA.x, c->wiperPivotA.y, c->wiperPivotA.z, c->wiperR1);
            w[1] = XMFLOAT4(c->wiperPivotB.x, c->wiperPivotB.y, c->wiperPivotB.z, c->wiperR0);
            w[2] = XMFLOAT4(c->wiperNormal.x, c->wiperNormal.y, c->wiperNormal.z, c->wiperSweep);
            w[3] = XMFLOAT4(c->wiperPark.x, c->wiperPark.y, c->wiperPark.z, c->wiperCount);
        }
    }
    else if (surfaces_.game == 2)
    {
        auto layouts = s2view::LoadInstruments(path);
        if (layouts.empty())
        {
            // Installed scenes are sealed by their receipt. An optional
            // local dial table must live outside that immutable directory.
            wchar_t local[MAX_PATH];
            const DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local, MAX_PATH);
            if (n && n < MAX_PATH && std::filesystem::path(local).is_absolute())
                layouts = s2view::LoadInstruments(path, std::filesystem::path(local) /
                                                       L"The Screamer Experience" / L"s2-instruments");
        }
        for (size_t k = 0; k < models_.size(); ++k)
        {
            auto& m = models_[k];
            m.seat = CabinSeat::Side;
            const size_t owner = OriginalModel(k);
            const auto glass = s2view::Measure(vertices_, indices_, m.body, m.glass);
            if (!glass.valid)
            {
                LogWarn("S2 interior: cannot locate the windscreen of model %zu", owner);
                continue;
            }
            const auto layout = owner < layouts.size() ? layouts[owner] : s2view::Instruments{};
            m.cowlZ = glass.cowl.z;
            m.drivingView = s2view::Build(vertices_, indices_, glass, layout);
            const auto& eye = m.drivingView.eye;
            LogInfo("S2 interior: model %zu eye (%.3f %.3f %.3f), cowl %.3f, instruments %s",
                    owner, eye.x, eye.y, eye.z, m.cowlZ, layout.measured ? "measured" : "geometric");
        }
    }
    else
    {
        LogInfo("No cockpit file (%s): cars keep the shader cabin, no drivers or wipers", WideToUtf8(cp).c_str());
    }
    return cockpits_.Count() > 0;
}
