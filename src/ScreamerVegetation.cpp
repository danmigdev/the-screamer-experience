// Realistic vegetation on the scene side (feat/vegetation): the VEG1 chunk of the .scrm, the
// classic plants cut off the track draw, and a headless check (--check-veg: no window, no
// device) that runs the renderer's CPU selection code along the race and reports statistics.

#include "ScreamerScene.h"

#include "S2Trees.h"
#include "Device.h"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>

using namespace DirectX;

void ScreamerScene::LoadVegetation(const uint8_t* data, size_t size, size_t& used)
{
    VegetationData v;
    used = 0;
    if (!ParseVegetationChunk(data, size, v, &used))
    {
        LogWarn("VEG1 chunk unreadable: realistic vegetation off");
        return;
    }
    // Every prototype range must lie in the index array and point at vegetation vertices.
    for (const VegetationPrototype& p : v.prototypes)
    {
        for (uint32_t s : {p.lod0Start, p.lod1Start})
        {
            const uint32_t n = s == p.lod0Start ? p.lod0Count : p.lod1Count;
            if (size_t(s) + n > indices_.size())
            {
                LogWarn("VEG1: prototype range outside the index array: realistic vegetation off");
                return;
            }
        }
    }
    if (size_t(v.vertexStart) + v.vertexCount > vertices_.size())
    {
        LogWarn("VEG1: vertex range outside the vertex array: realistic vegetation off");
        return;
    }
    vegetation_ = std::move(v);
    LogInfo("Realistic vegetation: %zu prototypes, %zu plants, %zu grass triangles, classic plants %u triangles",
            vegetation_.prototypes.size(), vegetation_.instances.size(), vegetation_.grassTris.size(),
            vegetation_.classicCount / 3);
}

void ScreamerScene::UseClassicVegetation(bool classic)
{
    if (surfaces_.game == 2 && atlasW_ == 256 && !paths_.empty())
    {
        const auto raised = s2trees::LiftOverhangs(vertices_, indices_, track_, atlas_, paths_[0].points);
        if (raised) LogInfo("S2 low foliage panels raised: %zu", raised);
    }
    // S2 tree cards and their contact proxies have already been replaced.
    if (classic && surfaces_.game != 2)
    {
        vegetation_ = VegetationData{}; // nothing realistic is drawn
        return;
    }
    if (vegetation_.Empty() || vegetation_.classicCount == 0) return;
    if (vegetation_.classicStart + vegetation_.classicCount != track_.indexStart + track_.indexCount)
    {
        LogWarn("Classic plants are not at the end of the track part: kept");
        return;
    }
    track_.indexCount -= vegetation_.classicCount;
    if (!draws_.empty()) draws_[0].mesh = track_;
}

namespace
{
// CPU copy of CSGrass (shaders/Vegetation.hlsl) without the texture and shadow lookups: how many
// clusters a frame places. scale: GrassDistanceScale.
uint32_t CountClusters(const GrassField& field, const std::vector<GrassTile>& tiles, const XMFLOAT3& eye,
                       const XMFLOAT4X4& vp, float scale)
{
    uint32_t count = 0;
    const XMMATRIX m = XMLoadFloat4x4(&vp);
    for (const GrassTile& tile : tiles)
    {
        const GrassTriangle& t = field.Triangles()[tile.tri];
        for (int ty = 0; ty < kGrassTileCells; ++ty)
            for (int tx = 0; tx < kGrassTileCells; ++tx)
            {
                const int j = tx + kGrassTileCells * ty;
                if (((j < 32 ? tile.maskLo >> j : tile.maskHi >> (j - 32)) & 1u) != 0) continue;
                const int cx = tile.cellX + tx, cz = tile.cellZ + ty;
                float px, pz;
                uint32_t h;
                GrassCellPoint(cx, cz, px, pz, h);
                const float ax = t.p0.x, az = t.p0.z, bx = t.p1.x, bz = t.p1.z, qx = t.p2.x, qz = t.p2.z;
                const float det = (bx - ax) * (qz - az) - (qx - ax) * (bz - az);
                if (std::fabs(det) < 1e-8f) continue;
                const float l1 = ((px - ax) * (qz - az) - (qx - ax) * (pz - az)) / det;
                const float l2 = ((bx - ax) * (pz - az) - (px - ax) * (bz - az)) / det;
                const float l0 = 1.0f - l1 - l2;
                if (l0 < 0.0f || l1 < 0.0f || l2 < 0.0f) continue;
                const XMFLOAT3 pos(t.p0.x * l0 + t.p1.x * l1 + t.p2.x * l2, t.p0.y * l0 + t.p1.y * l1 + t.p2.y * l2,
                                   t.p0.z * l0 + t.p1.z * l1 + t.p2.z * l2);
                const float e = scale * std::sqrt((pos.x - eye.x) * (pos.x - eye.x) + (pos.y - eye.y) * (pos.y - eye.y) +
                                                  (pos.z - eye.z) * (pos.z - eye.z));
                const uint32_t h2 = GrassHash(h ^ 0x9E3779B9u);
                const float rank = float(h2 & 0xFFFFu) / 65536.0f;
                const float density = (e < kGrassFullDistance ? 1.0f : std::pow(kGrassFullDistance / e, kGrassFalloff)) *
                                      std::clamp((kGrassMaxDistance - e) / (0.25f * kGrassMaxDistance), 0.0f, 1.0f);
                if (rank >= density) continue;
                const XMVECTOR c = XMVector4Transform(XMVectorSet(pos.x, pos.y + 0.3f, pos.z, 1.0f), m);
                const float w = XMVectorGetW(c);
                if (w <= 0.05f) continue;
                const float margin = 1.0f + 1.0f / w;
                if (std::fabs(XMVectorGetX(c) / w) > margin || std::fabs(XMVectorGetY(c) / w) > margin) continue;
                ++count;
            }
    }
    return std::min(count, kGrassMaxClusters);
}

// CPU copy of CSGrassFar: cards a frame places (and how many of them stand within 0.15 m of
// the road: none expected).
uint32_t CountCards(const GrassField& field, const std::vector<GrassTile>& tiles, const XMFLOAT3& eye, const XMFLOAT4X4& vp,
                    float scale)
{
    uint32_t count = 0;
    const XMMATRIX m = XMLoadFloat4x4(&vp);
    auto smooth = [](float e0, float e1, float x) {
        const float t = std::clamp((x - e0) / (e1 - e0), 0.0f, 1.0f);
        return t * t * (3.0f - 2.0f * t);
    };
    for (const GrassTile& tile : tiles)
    {
        const GrassTriangle& t = field.Triangles()[tile.tri];
        uint32_t words[4] = {tile.maskLo, tile.maskHi, 0, 0};
        std::memcpy(&words[2], &tile.yMin, 4);
        std::memcpy(&words[3], &tile.yMax, 4);
        for (int j = 0; j < kFarTileCells * kFarTileCells; ++j)
        {
            if (((words[j / 16] >> ((j % 16) * 2)) & 3u) == 0) continue;
            const int cx = tile.cellX + j % kFarTileCells, cz = tile.cellZ + j / kFarTileCells;
            const uint32_t h = GrassHash((uint32_t(cx) * 83492791u) ^ (uint32_t(cz) * 297121507u) ^ 0x27d4eb2du);
            const float px = (float(cx) + 0.1f + 0.8f * float(h & 0xFFFFu) / 65536.0f) * kFarGrassCell;
            const float pz = (float(cz) + 0.1f + 0.8f * float(h >> 16) / 65536.0f) * kFarGrassCell;
            const float ax = t.p0.x, az = t.p0.z, bx = t.p1.x, bz = t.p1.z, qx = t.p2.x, qz = t.p2.z;
            const float det = (bx - ax) * (qz - az) - (qx - ax) * (bz - az);
            if (std::fabs(det) < 1e-8f) continue;
            const float l1 = ((px - ax) * (qz - az) - (qx - ax) * (pz - az)) / det;
            const float l2 = ((bx - ax) * (pz - az) - (px - ax) * (bz - az)) / det;
            const float l0 = 1.0f - l1 - l2;
            if (l0 < 0.0f || l1 < 0.0f || l2 < 0.0f) continue;
            const XMFLOAT3 pos(t.p0.x * l0 + t.p1.x * l1 + t.p2.x * l2, t.p0.y * l0 + t.p1.y * l1 + t.p2.y * l2,
                               t.p0.z * l0 + t.p1.z * l1 + t.p2.z * l2);
            const float e = scale * std::sqrt((pos.x - eye.x) * (pos.x - eye.x) + (pos.y - eye.y) * (pos.y - eye.y) +
                                              (pos.z - eye.z) * (pos.z - eye.z));
            const float band = smooth(kFarGrassStart, kFarGrassFull, e) * (1.0f - smooth(kFarGrassEnd - 50.0f, kFarGrassEnd, e));
            if (band <= 0.0f) continue;
            const uint32_t h2 = GrassHash(h ^ 0x85EBCA6Bu);
            const float rank = float(h2 & 0xFFFFu) / 65536.0f;
            const float prob = FarCardProbability(e);
            if (rank >= prob) continue;
            if (band * std::clamp((prob - rank) / (0.25f * prob), 0.0f, 1.0f) < 0.02f) continue;
            const XMVECTOR c = XMVector4Transform(XMVectorSet(pos.x, pos.y + 0.4f, pos.z, 1.0f), m);
            const float w = XMVectorGetW(c);
            if (w <= 0.05f) continue;
            const float margin = 1.0f + 1.0f / w;
            if (std::fabs(XMVectorGetX(c) / w) > margin || std::fabs(XMVectorGetY(c) / w) > margin) continue;
            ++count;
        }
    }
    return std::min(count, kFarMaxCards);
}
} // namespace

int ScreamerScene::CheckVegetation(float aspect, double seconds, double step, const std::string& pathCsv,
                                   float renderHeight)
{
    if (vegetation_.Empty())
    {
        LogError("--check-veg: no VEG1 vegetation in this track (export with tools/export_track.py)");
        return 1;
    }
    const VegetationData& v = vegetation_;
    int problems = 0;
    // Static checks: ranges, vertex patterns (alpha-tested leaves / opaque bark, plant bit 14),
    // layer addresses inside the atlas, wind attributes.
    for (uint32_t k = v.vertexStart; k < v.vertexStart + v.vertexCount; ++k)
    {
        const Vertex& x = vertices_[k];
        const uint32_t pat = x.pattern & 0xFFu;
        if ((pat != 5 && pat != 6) || (x.pattern & 0x4000u) == 0 || !std::isfinite(x.pos.x) || !std::isfinite(x.normal.y))
        {
            if (problems++ < 8) LogWarn("vegetation vertex %u: pattern 0x%x", k, x.pattern);
        }
        const VegetationWindVertex& w = v.wind[k - v.vertexStart];
        if (w.layer >= v.layerTexBase.size() && problems++ < 8) LogWarn("vegetation vertex %u: layer %u", k, w.layer);
    }
    for (size_t p = 0; p < v.prototypes.size(); ++p)
    {
        const VegetationPrototype& pr = v.prototypes[p];
        for (int l = 0; l < 2; ++l)
        {
            const uint32_t s = l ? pr.lod1Start : pr.lod0Start, n = l ? pr.lod1Count : pr.lod0Count;
            for (uint32_t k = s; k < s + n; ++k)
                if (indices_[k] < v.vertexStart || indices_[k] >= v.vertexStart + v.vertexCount)
                {
                    if (problems++ < 8) LogWarn("prototype %zu lod%d: index %u outside the vegetation", p, l, indices_[k]);
                    break;
                }
        }
    }
    for (uint32_t b : v.layerTexBase)
        if (b % 256 != 0 || b / 256 + v.layerSize > atlasH_)
        {
            if (problems++ < 8) LogWarn("layer at %u outside the atlas (%u rows)", b, atlasH_);
        }
    const auto tb = std::chrono::steady_clock::now();
    GrassField field;
    field.Build(vertices_, indices_, v.grassTris, v.classicStart);
    const double buildMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - tb).count();
    uint64_t lod0 = 0, lod1 = 0, inst0 = 0, inst1 = 0;
    for (const VegetationPrototype& p : v.prototypes)
    {
        lod0 += p.lod0Count / 3;
        lod1 += p.lod1Count / 3;
    }
    for (const VegetationInstance& i : v.instances)
    {
        inst0 += v.prototypes[i.proto].lod0Count / 3;
        inst1 += v.prototypes[i.proto].lod1Count / 3;
    }
    LogInfo("check-veg: %zu prototypes (%llu / %llu triangles), %zu plants (instanced LOD0 %llu, LOD1 %llu), "
            "classic plants %u triangles, %u layers",
            v.prototypes.size(), (unsigned long long)lod0, (unsigned long long)lod1, v.instances.size(),
            (unsigned long long)inst0, (unsigned long long)inst1, v.classicCount / 3, unsigned(v.layerTexBase.size()));
    const double cells = std::max(1.0, field.Area() / (kGrassCell * kGrassCell));
    LogInfo("check-veg: grass %zu triangles, %.0f m2, %zu tiles of %.2f m; %zu of %.0f cells under the road or other "
            "ground (%.1f %%)", field.Triangles().size(), field.Area(), field.TileCount(), kGrassCell * kGrassTileCells,
            field.MaskedCells(), cells, 100.0 * field.MaskedCells() / cells);
    LogInfo("check-veg: ground fill: %zu grass triangles, %zu kept (cards within %.0f m / blades within %.0f m of the "
            "track's own ground and not under it), %zu tiles, %.0f m2", field.Fill().triangles, field.Fill().kept,
            kFarFillReach, GrassField::kFillReach, field.Fill().tiles, field.Fill().area);
    {
        const size_t* c = field.FarClearance();
        const double all = std::max<double>(1.0, double(c[0] + c[1] + c[2] + c[3]));
        LogInfo("check-veg: far band: %zu tiles of %.2f m, cells by road clearance: none %.2f %%, >= %.2f m %.2f %%, "
                ">= %.2f m %.2f %%, >= %.2f m %.2f %%; grass-ground triangles %zu; field built in %.0f ms",
                field.FarTileCount(), kFarGrassCell * kFarTileCells, 100.0 * c[0] / all, kFarClearanceRing[0],
                100.0 * c[1] / all, kFarClearanceRing[1], 100.0 * c[2] / all, kFarClearanceRing[2], 100.0 * c[3] / all,
                field.GroundTriangles().size(), buildMs);
    }
    // Impostors: baked as the renderer bakes them (no device): time, coverage per prototype.
    {
        UINT aw = 0, ah = 0;
        const std::vector<uint8_t>* atlas = Atlas(aw, ah);
        std::vector<std::vector<uint8_t>> levels;
        uint32_t mips = 1;
        VegetationLayers(v, atlas, aw, ah, levels, mips);
        ImpostorAtlas imp;
        if (!BakeImpostors(v, vertices_, indices_, levels, v.layerSize, mips, imp))
        {
            LogWarn("check-veg: impostor bake failed");
            ++problems;
        }
        else
        {
            float lo = 1.0f, hi = 0.0f;
            for (float c : imp.coverage)
            {
                lo = std::min(lo, c);
                hi = std::max(hi, c);
                if (c < 0.01f && problems++ < 8) LogWarn("check-veg: an impostor with no coverage");
            }
            const double layerBytes = double(kImpostorSize) * kImpostorSize * 4.0;
            LogInfo("check-veg: impostors: %u prototypes x %u views of %u^2 baked in %.0f ms, coverage %.2f .. %.2f, "
                    "%.1f MB with mips (colour + normal)", imp.prototypes, imp.views, kImpostorSize, imp.milliseconds, lo,
                    hi, 2.0 * imp.prototypes * imp.views * layerBytes * 4.0 / 3.0 / 1048576.0);
            if (!pathCsv.empty())
            {
                // Raw dumps for tools/grass_far.py (prototype-major layers of RGBA8, 128 x 128).
                const std::string base = pathCsv.substr(0, pathCsv.find_last_of('.'));
                for (int which = 0; which < 2; ++which)
                {
                    const std::string name = base + (which ? "_impostor_normal.bin" : "_impostor_colour.bin");
                    FILE* f = nullptr;
                    if (fopen_s(&f, name.c_str(), "wb") == 0 && f)
                    {
                        const std::vector<uint8_t>& data = which ? imp.normal : imp.color;
                        fwrite(data.data(), 1, data.size(), f);
                        fclose(f);
                    }
                }
            }
        }
    }

    // Along the race: chase camera of the followed car (statistics), then the trackside camera;
    // both with the renderer's selection code. Also picks shot times for the on-screen checks:
    // per species the plant best framed for a close-up, the camera facing the sun with the most
    // near plants (translucency), the most grass.
    VegetationDrawList list;
    std::vector<GrassTile> tiles, farTiles;
    double sumTris = 0, sumVis = 0, sumLod0 = 0, sumImp = 0, sumTiles = 0, sumClusters = 0, sumFar = 0, sumCards = 0;
    uint64_t maxTris = 0;
    uint32_t maxTiles = 0, maxClusters = 0, maxFar = 0, maxCards = 0, frames = 0;
    struct Shot
    {
        double t = -1.0;
        float score = 1e30f, dist = 0.0f;
    };
    static const char* kKind[5] = {"tree", "pine", "palm", "bush", "strip"};
    Shot closeUp[2][5], sunward[2], grassShot[2], farShot[2];
    XMFLOAT3 sunDir(0.45f, 0.55f, -0.70f); // Renderer.cpp
    XMStoreFloat3(&sunDir, XMVector3Normalize(XMLoadFloat3(&sunDir)));
    const float sunH = std::sqrt(sunDir.x * sunDir.x + sunDir.z * sunDir.z);
    VegetationSelectParams sp;
    sp.drawDistance = VegetationDrawDistance(FogDensity(), 3000.0f);
    float scaleMin = 10.0f, scaleMax = 0.0f;
    for (int mode = 0; mode < 2; ++mode)
    for (double t = 0.0; t <= seconds; t += step)
    {
        Update(t, mode == 0 ? CameraMode::Chase : CameraMode::Static);
        const CameraState& cam = Camera();
        const XMMATRIX view = XMMatrixLookAtLH(XMLoadFloat3(&cam.eye), XMLoadFloat3(&cam.target), XMVectorSet(0, 1, 0, 0));
        const XMMATRIX proj = XMMatrixPerspectiveFovLH(cam.fovY, aspect, 3000.0f, 0.1f);
        XMFLOAT4X4 vp;
        XMStoreFloat4x4(&vp, view * proj);
        const float scale = GrassDistanceScale(vp, renderHeight);
        scaleMin = std::min(scaleMin, scale);
        scaleMax = std::max(scaleMax, scale);
        SelectVegetation(v, cam.eye, vp, list, nullptr, sp);
        field.Select(cam.eye, vp, tiles, kGrassMaxTiles, scale);
        field.SelectFar(cam.eye, vp, (kFarGrassStart - 2.0f) / scale, kFarGrassEnd / scale, farTiles, kFarMaxTiles);
        const uint32_t clusters = CountClusters(field, tiles, cam.eye, vp, scale);
        const uint32_t cards = CountCards(field, farTiles, cam.eye, vp, scale);
        {
            const XMMATRIX m = XMLoadFloat4x4(&vp);
            for (const VegetationDrawList::Range& rg : list.ranges)
            {
                if (rg.lod != 0) continue;
                for (uint32_t ri = rg.first; ri < rg.first + rg.count; ++ri)
                {
                    const VegetationDrawRecord& r = list.records[ri];
                    const VegetationInstance& in = v.instances[r.instance];
                    const VegetationPrototype& pr = v.prototypes[in.proto];
                    const float cy = in.pos.y + pr.centre.y * in.scale;
                    const XMVECTOR c = XMVector4Transform(XMVectorSet(in.pos.x, cy, in.pos.z, 1.0f), m);
                    const float w = XMVectorGetW(c);
                    if (w <= 0.1f) continue;
                    const float nx = XMVectorGetX(c) / w, ny = XMVectorGetY(c) / w;
                    if (std::fabs(nx) > 0.45f || std::fabs(ny) > 0.6f) continue;
                    const float d = std::sqrt((in.pos.x - cam.eye.x) * (in.pos.x - cam.eye.x) +
                                              (cy - cam.eye.y) * (cy - cam.eye.y) + (in.pos.z - cam.eye.z) * (in.pos.z - cam.eye.z));
                    const float want = std::max(8.0f, 2.2f * pr.radius * in.scale); // whole plant in the frame
                    const float score = std::fabs(d - want) / want + std::fabs(nx) * 0.5f;
                    Shot& sh = closeUp[mode][std::min<uint32_t>(pr.kind, 4)];
                    if (score < sh.score) sh = {t, score, d};
                }
            }
            const float fx = cam.target.x - cam.eye.x, fz = cam.target.z - cam.eye.z;
            const float fl = std::sqrt(fx * fx + fz * fz);
            if (fl > 1e-3f && (fx * sunDir.x + fz * sunDir.z) / (fl * sunH) > 0.75f)
            {
                const float score = -float(list.lod0);
                if (score < sunward[mode].score) sunward[mode] = {t, score, 0.0f};
            }
            if (-float(clusters) < grassShot[mode].score) grassShot[mode] = {t, -float(clusters), 0.0f};
            if (-float(cards) < farShot[mode].score) farShot[mode] = {t, -float(cards), 0.0f};
        }
        if (mode == 1) continue; // statistics: chase camera only
        sumTris += double(list.triangles);
        sumVis += list.visible;
        sumLod0 += list.lod0;
        sumImp += list.impostors;
        sumTiles += tiles.size();
        sumClusters += clusters;
        sumFar += farTiles.size();
        sumCards += cards;
        maxTris = std::max<uint64_t>(maxTris, list.triangles);
        maxTiles = std::max<uint32_t>(maxTiles, uint32_t(tiles.size()));
        maxClusters = std::max(maxClusters, clusters);
        maxFar = std::max<uint32_t>(maxFar, uint32_t(farTiles.size()));
        maxCards = std::max(maxCards, cards);
        ++frames;
    }
    const double f = std::max(1u, frames);
    const double bladeTris = 5.0 * kGrassBlades; // near clusters; far ones draw fewer blades
    LogInfo("check-veg: %u camera positions over %.0f s: trees %.0f triangles mean, %llu max; %.1f plants visible, "
            "%.1f at LOD0, %.1f impostors",
            frames, seconds, sumTris / f, (unsigned long long)maxTris, sumVis / f, sumLod0 / f, sumImp / f);
    LogInfo("check-veg: grass %.0f tiles mean (%u max, cap %u), %.0f clusters mean (%u max, cap %u), "
            "<= %.0f blade triangles mean (%.0f max); distance scale %.2f .. %.2f at %.0f lines",
            sumTiles / f, maxTiles, kGrassMaxTiles, sumClusters / f, maxClusters, kGrassMaxClusters,
            sumClusters / f * bladeTris, maxClusters * bladeTris, scaleMin, scaleMax, renderHeight);
    LogInfo("check-veg: far grass %.0f tiles mean (%u max, cap %u), %.0f cards mean (%u max, cap %u), %.0f card "
            "triangles mean (%u max), %.0f compute threads mean",
            sumFar / f, maxFar, kFarMaxTiles, sumCards / f, maxCards, kFarMaxCards, 2.0 * sumCards / f, 2 * maxCards,
            sumFar / f * 64.0);
    for (int mode = 0; mode < 2; ++mode)
    {
        std::string line;
        char item[96];
        for (int k = 0; k < 5; ++k)
            if (closeUp[mode][k].t >= 0.0)
            {
                snprintf(item, sizeof(item), " %s --time %.0f (%.0f m);", kKind[k], closeUp[mode][k].t, closeUp[mode][k].dist);
                line += item;
            }
        if (sunward[mode].t >= 0.0)
        {
            snprintf(item, sizeof(item), " against the sun --time %.0f (%.0f plants at LOD0);", sunward[mode].t,
                     -sunward[mode].score);
            line += item;
        }
        if (grassShot[mode].t >= 0.0)
        {
            snprintf(item, sizeof(item), " grass --time %.0f (%.0f clusters);", grassShot[mode].t, -grassShot[mode].score);
            line += item;
        }
        if (farShot[mode].t >= 0.0)
        {
            snprintf(item, sizeof(item), " far grass --time %.0f (%.0f cards)", farShot[mode].t, -farShot[mode].score);
            line += item;
        }
        LogInfo("check-veg: shots, %s camera:%s", mode == 0 ? "chase" : "static", line.c_str());
    }

    // Fades at 60 Hz along the race (chase camera, the renderer's stateful selection): LOD
    // transitions started, the most plants fading at once, the largest share of a plant's
    // coverage that changes in one frame (kVegFadeSeconds bounds it at 1 / 36), and the camera
    // path for tools/grass_far.py.
    {
        FILE* csv = nullptr;
        if (!pathCsv.empty() && fopen_s(&csv, pathCsv.c_str(), "w") != 0) csv = nullptr;
        if (csv) fprintf(csv, "t,eye_x,eye_y,eye_z,target_x,target_y,target_z,fov_y\n");
        const double fadeSeconds = std::min(seconds, 90.0);
        VegetationLodState state;
        VegetationSelectParams fp = sp;
        fp.dt = 1.0f / 60.0f;
        uint32_t maxFading = 0, maxImp = 0, cuts = 0;
        uint64_t trisImp = 0, trisNoImp = 0, n60 = 0;
        VegetationDrawList noImp;
        VegetationSelectParams np = sp;
        np.impostors = false;
        XMFLOAT3 last = {};
        for (int i = 0; i <= int(fadeSeconds * 60.0); ++i)
        {
            const double t = i / 60.0;
            Update(t, CameraMode::Chase);
            const CameraState& cam = Camera();
            if (csv)
                fprintf(csv, "%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.5f\n", t, cam.eye.x, cam.eye.y, cam.eye.z, cam.target.x,
                        cam.target.y, cam.target.z, cam.fovY);
            const XMMATRIX view = XMMatrixLookAtLH(XMLoadFloat3(&cam.eye), XMLoadFloat3(&cam.target), XMVectorSet(0, 1, 0, 0));
            const XMMATRIX proj = XMMatrixPerspectiveFovLH(cam.fovY, aspect, 3000.0f, 0.1f);
            XMFLOAT4X4 vp;
            XMStoreFloat4x4(&vp, view * proj);
            if (i > 0)
            {
                const float jx = cam.eye.x - last.x, jy = cam.eye.y - last.y, jz = cam.eye.z - last.z;
                cuts += jx * jx + jy * jy + jz * jz > kVegJumpDistance * kVegJumpDistance;
            }
            last = cam.eye;
            SelectVegetation(v, cam.eye, vp, list, &state, fp);
            maxFading = std::max(maxFading, list.fading);
            maxImp = std::max(maxImp, list.impostors);
            if (i % 30 == 0)
            {
                SelectVegetation(v, cam.eye, vp, noImp, nullptr, np);
                trisImp += list.triangles;
                trisNoImp += noImp.triangles;
                ++n60;
            }
        }
        if (csv) fclose(csv);
        LogInfo("check-veg: fades at 60 Hz over %.0f s: %llu LOD transitions (%.2f / s), at most %u plants fading at once, "
                "%u impostors at most, %u camera cuts; tree triangles with impostors %.0f mean vs %.0f without (%.0f %%); "
                "coverage change per frame <= %.3f of a plant (fade %.2f s)",
                fadeSeconds, (unsigned long long)state.transitions, state.transitions / std::max(fadeSeconds, 1.0), maxFading,
                maxImp, cuts, n60 ? double(trisImp) / n60 : 0.0, n60 ? double(trisNoImp) / n60 : 0.0,
                trisNoImp ? 100.0 * double(trisImp) / double(trisNoImp) : 100.0, 1.0 / (60.0 * kVegFadeSeconds),
                kVegFadeSeconds);
        if (csv) LogInfo("check-veg: camera path -> %s", pathCsv.c_str());
    }
    const double mb = 1.0 / 1048576.0;
    LogInfo("check-veg: GPU memory: vegetation vertices %.1f MB, wind %.1f MB, layers %.1f MB, grass triangles %.1f MB, "
            "clusters + cards %.1f MB, tiles %.2f MB x %u, grass-ground list %.2f MB",
            v.vertexCount * 48.0 * mb, v.vertexCount * 8.0 * mb, v.layerTexBase.size() * 256.0 * 256 * 4 * 4 / 3 * mb,
            field.Triangles().size() * 80.0 * mb, (kGrassMaxClusters + kFarMaxCards) * 32.0 * mb,
            (kGrassMaxTiles + kFarMaxTiles) * double(sizeof(GrassTile)) * mb, Device::kFramesInFlight,
            field.GroundTriangles().size() * 4.0 * mb);
    if (problems) LogError("check-veg: %d problems", problems);
    else LogInfo("check-veg: OK");
    return problems ? 1 : 0;
}
