// Environment damage hooks of ScreamerScene (src/EnvDamage.* holds the model): the pool, the patch
// and debris draws and the combined deform set at the first Update, contacts / tyres -> marks,
// patches and trampled grass every Update, the scripted --env-damage-test, statistics and dumps.

#include "ScreamerScene.h"

#include "Renderer.h" // Renderer::WritePng (trample previews)

#include <cmath>
#include <cstring>
#include <cwchar>
#include <fstream>

using namespace DirectX;

namespace
{
double NowMs()
{
    LARGE_INTEGER q, f;
    QueryPerformanceCounter(&q);
    QueryPerformanceFrequency(&f);
    return double(q.QuadPart) * 1000.0 / double(f.QuadPart);
}

void AppendText(const std::wstring& path, const std::string& text)
{
    std::ofstream f(path, std::ios::binary | std::ios::app);
    f << text;
}

uint32_t AtlasTexel(const std::vector<uint8_t>& atlas, UINT w, UINT h, uint32_t addr)
{
    if (w != 256 || size_t(addr) >= size_t(w) * h) return 0xFF808080u;
    const uint8_t* t = atlas.data() + size_t(addr) * 4;
    return uint32_t(t[0]) | (uint32_t(t[1]) << 8) | (uint32_t(t[2]) << 16) | (uint32_t(t[3]) << 24);
}
} // namespace

const EnvDamageView* ScreamerScene::EnvDamage() const
{
    return envEnabled_ && envPrepared_ && env_.Prepared() ? &env_.View() : nullptr;
}

void ScreamerScene::ConfigureEnvDamage(bool enabled, bool test, const std::wstring& dumpDir, float recoverSeconds, bool verbose)
{
    envEnabled_ = enabled;
    envTest_ = enabled && test;
    envDump_ = enabled ? dumpDir : std::wstring();
    env_.settings.enabled = enabled;
    env_.settings.recoverSeconds = std::max(0.0f, recoverSeconds);
    env_.settings.verbose = verbose || test;
    if (!envDump_.empty())
    {
        CreateDirectoryW(envDump_.c_str(), nullptr);
        std::ofstream(envDump_ + L"\\env_damage_report.txt", std::ios::binary | std::ios::trunc)
            << "OpenScreamer RTX environment damage report" << (envTest_ ? " (--env-damage-test)" : "") << "\n";
    }
    LogInfo("Environment damage %s%s, flattened grass recovers over %.0f s%s", enabled ? "on" : "off (--no-env-damage)",
            envTest_ ? ", scripted test (--env-damage-test)" : "", env_.settings.recoverSeconds,
            env_.settings.recoverSeconds <= 0.0f ? " (never)" : "");
}

void ScreamerScene::ResetEnvironment()
{
    if (!env_.Prepared()) return;
    env_.Reset(indices_);
    env_.FillDraws(env_.HasPool() ? &draws_[envPatchDrawStart_] : nullptr, env_.HasPool() ? &draws_[envDebrisDrawStart_] : nullptr,
                   static_cast<uint32_t>(carInstances_));
    SyncDeformations();
    LogInfo("Environment damage: walls, grass and marks restored");
}

void ScreamerScene::BuildEnvIndex()
{
    if (!envEnabled_) return;
    // The classic plants at the end of the track part (cut off the drawn track when the realistic
    // vegetation is used, kept in --sim-only): never wall material.
    MeshRange exclude = {};
    if (!vegetation_.Empty() && vegetation_.classicCount > 0) exclude = MeshRange{vegetation_.classicStart, vegetation_.classicCount};
    std::vector<const std::vector<XMFLOAT3>*> lines;
    for (const Path& p : paths_) lines.push_back(&p.points);
    env_.BuildIndex(vertices_, indices_, track_, exclude, atlas_, atlasW_, atlasH_, lines);
}

void ScreamerScene::PrepareEnvDamage()
{
    envPrepared_ = true;
    if (!envEnabled_ || cars_.empty() || models_.empty()) return;
    const double start = NowMs();
    BuildEnvIndex();
    env_.Prepare(vertices_, indices_);

    // Paint of every car model: the most saturated body colour, area-weighted (paint transfer).
    carPaint_.assign(models_.size(), XMFLOAT3(0.6f, 0.12f, 0.1f));
    for (size_t m = 0; m < models_.size(); ++m)
    {
        const MeshRange& body = models_[m].body;
        double r = 0, g = 0, b = 0, w = 0;
        for (uint32_t i = body.indexStart; i + 2 < body.indexStart + body.indexCount && i + 2 < indices_.size(); i += 3)
        {
            const Vertex& a = vertices_[indices_[i]];
            const Vertex& bb = vertices_[indices_[i + 1]];
            const Vertex& c = vertices_[indices_[i + 2]];
            if (a.pattern & 0x8000u) continue; // glass
            const XMFLOAT3 e1(bb.pos.x - a.pos.x, bb.pos.y - a.pos.y, bb.pos.z - a.pos.z);
            const XMFLOAT3 e2(c.pos.x - a.pos.x, c.pos.y - a.pos.y, c.pos.z - a.pos.z);
            const XMFLOAT3 cr(e1.y * e2.z - e1.z * e2.y, e1.z * e2.x - e1.x * e2.z, e1.x * e2.y - e1.y * e2.x);
            const double area = 0.5 * std::sqrt(double(cr.x) * cr.x + double(cr.y) * cr.y + double(cr.z) * cr.z);
            uint32_t col = a.color;
            const uint32_t pattern = a.pattern & 0xFFu;
            if ((pattern == kPatternAtlas || pattern == kPatternAtlasAlpha) && atlasW_ == 256)
            {
                const float u = (a.uv.x + bb.uv.x + c.uv.x) / 3.0f, v = (a.uv.y + bb.uv.y + c.uv.y) / 3.0f;
                const int mu = int(a.texSize & 0xFFFFu), mv = int(a.texSize >> 16);
                const int tu = std::clamp(int(std::floor(u * float(mu + 1) / 256.0f)), 0, mu);
                const int tv = std::clamp(int(std::floor(v * float(mv + 1) / 256.0f)), 0, mv);
                col = AtlasTexel(atlas_, atlasW_, atlasH_, a.texBase + uint32_t(tv) * 256u + uint32_t(tu));
            }
            const float cr0 = float(col & 255u) / 255.0f, cg = float((col >> 8) & 255u) / 255.0f, cb = float((col >> 16) & 255u) / 255.0f;
            const float mx = std::max({cr0, cg, cb}), mn = std::min({cr0, cg, cb});
            if (mx < 0.08f) continue;
            const float sat = (mx - mn) / mx;
            const double wt = area * (0.04 + 6.0 * sat * sat);
            r += cr0 * wt, g += cg * wt, b += cb * wt, w += wt;
        }
        if (w > 0.0) carPaint_[m] = XMFLOAT3(float(r / w), float(g / w), float(b / w));
    }

    DrawItem hidden = {};
    XMStoreFloat4x4(&hidden.world, XMMatrixIdentity());
    hidden.prevWorld = hidden.world;
    hidden.tint = XMFLOAT4(1, 1, 1, 1);
    hidden.deform = 0xFFFFFFFFu;
    envPatchDrawStart_ = draws_.size();
    if (env_.HasPool()) draws_.resize(draws_.size() + EnvironmentDamage::kPatchSlots, hidden);
    envDebrisDrawStart_ = draws_.size(); // chunks come off concrete patches: none without the pool
    if (env_.HasPool()) draws_.resize(draws_.size() + EnvironmentDamage::kDebrisSlots, hidden);

    // The patches are deform instances after the cars' (the renderer takes one set: per-slot
    // records, one BLAS per instance and frame slot).
    if (env_.HasPool())
    {
        const DeformSet* cars = damage_.Ready() ? &damage_.Deformations() : nullptr;
        deformAll_ = cars ? *cars : DeformSet{};
        carInstances_ = deformAll_.instances.size();
        carRecords_ = deformAll_.vertices.size();
        deformSynced_.clear();
        for (const DeformInstance& inst : deformAll_.instances) deformSynced_.push_back(inst.version);
        const std::vector<DeformVertex>& records = env_.Records();
        for (uint32_t s = 0; s < EnvironmentDamage::kPatchSlots; ++s)
        {
            DeformInstance inst;
            inst.offset = static_cast<uint32_t>(carRecords_ + size_t(s) * EnvironmentDamage::kPatchVertices);
            inst.firstVertex = env_.PatchFirstVertex(s);
            inst.vertexCount = EnvironmentDamage::kPatchVertices;
            inst.blasMesh = env_.PatchMesh(s);
            inst.version = env_.RecordVersion(s);
            deformAll_.instances.push_back(inst);
        }
        deformAll_.vertices.insert(deformAll_.vertices.end(), records.begin(), records.end());
        deformCombined_ = true;
    }
    env_.FillDraws(env_.HasPool() ? &draws_[envPatchDrawStart_] : nullptr, env_.HasPool() ? &draws_[envDebrisDrawStart_] : nullptr,
                   static_cast<uint32_t>(carInstances_));
    LogInfo("Environment damage: prepared in %.1f ms (%zu car instances + %u patch instances, %.1f MB of records)",
            NowMs() - start, carInstances_, env_.HasPool() ? EnvironmentDamage::kPatchSlots : 0u,
            deformAll_.vertices.size() * sizeof(DeformVertex) / 1048576.0);
}

void ScreamerScene::SyncDeformations()
{
    if (!deformCombined_) return;
    if (damage_.Ready())
    {
        const DeformSet& cars = damage_.Deformations();
        for (size_t i = 0; i < carInstances_ && i < cars.instances.size(); ++i)
        {
            const DeformInstance& src = cars.instances[i];
            if (src.version == deformSynced_[i]) continue;
            if (size_t(src.offset) + src.vertexCount <= cars.vertices.size() &&
                size_t(src.offset) + src.vertexCount <= carRecords_)
                std::copy(cars.vertices.begin() + src.offset, cars.vertices.begin() + src.offset + src.vertexCount,
                          deformAll_.vertices.begin() + src.offset);
            deformAll_.instances[i] = src;
            deformSynced_[i] = src.version;
        }
    }
    const std::vector<DeformVertex>& records = env_.Records();
    for (uint32_t s = 0; s < EnvironmentDamage::kPatchSlots; ++s)
    {
        DeformInstance& inst = deformAll_.instances[carInstances_ + s];
        const uint64_t v = env_.RecordVersion(s);
        if (inst.version == v) continue;
        const size_t from = size_t(s) * EnvironmentDamage::kPatchVertices;
        std::copy(records.begin() + from, records.begin() + from + EnvironmentDamage::kPatchVertices,
                  deformAll_.vertices.begin() + inst.offset);
        inst.version = v;
    }
}

void ScreamerScene::UpdateEnvDamage(double t)
{
    if (!envPrepared_) PrepareEnvDamage();
    if (!envEnabled_ || !env_.Prepared()) return;
    const double start = NowMs();
    const size_t cars = cars_.size();
    envCars_.resize(cars);
    for (size_t k = 0; k < cars; ++k)
    {
        EnvironmentDamage::CarInfo& c = envCars_[k];
        const CarModel& m = models_[k % models_.size()];
        c.pos = carPositions_[k];
        c.fwd = cars_[k].fwd;
        c.vel = k < carVel_.size() ? carVel_[k] : XMFLOAT3(0, 0, 0);
        c.halfW = m.halfW;
        c.halfL = m.halfL;
        c.paint = carPaint_.empty() ? XMFLOAT3(0.6f, 0.12f, 0.1f) : carPaint_[k % carPaint_.size()];
    }
    // The car damage's pieces lying still (their grass gets flattened).
    envResting_.clear();
    if (debrisDrawStart_ > 0)
        for (size_t i = 0; i < CarDamage::kDebrisSlots && debrisDrawStart_ + i < draws_.size(); ++i)
        {
            const DrawItem& d = draws_[debrisDrawStart_ + i];
            if (d.mesh.indexCount == 0) continue;
            const float dx = d.world._41 - d.prevWorld._41, dy = d.world._42 - d.prevWorld._42, dz = d.world._43 - d.prevWorld._43;
            if (dx * dx + dy * dy + dz * dz < 1e-6f) envResting_.push_back(XMFLOAT3(d.world._41, d.world._42, d.world._43));
        }
    env_.Update(t, contacts_, tyres_, envCars_, envResting_, vertices_, indices_);
    env_.FillDraws(env_.HasPool() ? &draws_[envPatchDrawStart_] : nullptr, env_.HasPool() ? &draws_[envDebrisDrawStart_] : nullptr,
                   static_cast<uint32_t>(carInstances_));
    SyncDeformations();
    if (t < envTime_ - 1e-6) envDumpCheckpoint_ = 0;
    envTime_ = t;
    const double ms = NowMs() - start;
    envMs_ += ms;
    envMaxMs_ = std::max(envMaxMs_, ms);
    ++envFrames_;

    // Dumps along the scripted test: every patch once the impacts have settled.
    static const double kCheckpoints[] = {4.0, 8.0};
    if (!envDump_.empty() && envTest_)
        while (envDumpCheckpoint_ < 2 && t >= kCheckpoints[envDumpCheckpoint_])
        {
            char label[32];
            snprintf(label, sizeof(label), "t%.0f", kCheckpoints[envDumpCheckpoint_]);
            DumpEnv(label);
            ++envDumpCheckpoint_;
        }
}

void ScreamerScene::DumpEnv(const std::string& label)
{
    if (envDump_.empty()) return;
    for (uint32_t s = 0; s < EnvironmentDamage::kPatchSlots; ++s)
    {
        if (!env_.PatchActive(s)) continue;
        wchar_t name[96];
        swprintf_s(name, L"\\patch%02u_%hs.ply", s, label.c_str());
        if (!env_.DumpPatch(s, envDump_ + name, vertices_, atlas_, atlasW_, atlasH_))
            LogWarn("Environment damage: cannot write %s", WideToUtf8(envDump_ + name).c_str());
    }
    char head[96];
    snprintf(head, sizeof(head), "\n[%s, %.2f s] %u active patches\n", label.c_str(), envTime_, env_.ActivePatches());
    AppendText(envDump_ + L"\\env_damage_report.txt", head + env_.Describe());
}

// ---- --env-damage-test ------------------------------------------------------------------------
// Scripted cars on racing line 0, where the track offers it: a hard hit into a guard rail (car 0),
// a long scrape along a wall (car 1), a car cutting across a grass verge (car 2), a hard hit into
// concrete (car 3, chips and debris) and into a fence or post (car 4) when there is one. The sites
// are searched on the track (collision world rays, the environment's wall classes and ground);
// the cars are launched like --crash-test's (no driver until their script ends) and pushed
// sideways by EnvTestStep (into the wall, onto the grass). The others wait on the grid.

void ScreamerScene::SetupEnvDamageTest()
{
    envTestCars_.clear();
    BuildEnvIndex();
    if (cars_.size() < 4 || paths_.empty()) return;
    const Path& line = paths_[0];
    const XMVECTOR worldUp = XMVectorSet(0, 1, 0, 0);
    struct Sample
    {
        float s = 0.0f, side = 0.0f, dist = 0.0f;
        int kind = -1;
        XMFLOAT3 point = {};
    };
    auto straight = [&](float s) {
        for (float a = s - 60.0f; a <= s + 15.0f; a += 5.0f)
            if (std::fabs(Curvature(line, a)) > 0.006f) return false;
        return true;
    };
    auto frame = [&](float s, XMFLOAT3& pos, XMFLOAT3& right) {
        const PathFrame f = SamplePath(line, s);
        pos = f.pos;
        XMStoreFloat3(&right, XMVector3Normalize(XMVector3Cross(worldUp, XMVector3Normalize(XMVectorSetY(XMLoadFloat3(&f.fwd), 0.0f)))));
    };
    std::vector<Sample> walls;
    for (float s = 80.0f; s < line.length - 80.0f; s += 3.0f)
    {
        XMFLOAT3 pos, right;
        frame(s, pos, right);
        for (float side : {-1.0f, 1.0f})
        {
            // A wall standing upright at car height (the same distance low and high).
            const XMFLOAT3 origin(pos.x, pos.y + 0.6f, pos.z);
            const XMFLOAT3 dir(right.x * side, 0.0f, right.z * side);
            const float d = world_.RayWall(origin, dir, 14.0f);
            if (d < 2.5f || d > 12.0f) continue;
            const float dLow = world_.RayWall(XMFLOAT3(pos.x, pos.y + 0.3f, pos.z), dir, 14.0f);
            const float dHigh = world_.RayWall(XMFLOAT3(pos.x, pos.y + 0.95f, pos.z), dir, 14.0f);
            if (std::fabs(dLow - d) > 0.3f || std::fabs(dHigh - d) > 0.3f) continue;
            Sample w;
            w.s = s;
            w.side = side;
            w.dist = d;
            w.point = XMFLOAT3(origin.x + dir.x * d, origin.y, origin.z + dir.z * d);
            XMFLOAT3 hit;
            w.kind = env_.ClassifyAt(w.point, XMFLOAT3(-dir.x, 0.0f, -dir.z), &hit);
            if (w.kind < 0) continue;
            w.point = hit;
            walls.push_back(w);
        }
    }
    std::vector<float> taken;
    auto clear = [&](float s) {
        for (float u : taken)
            if (std::fabs(s - u) < 150.0f) return false;
        return true;
    };
    // A site of one wall class for 6 m either side (the car may hit a little off the sample).
    auto findWall = [&](int kind, Sample& out) {
        for (size_t i = 0; i < walls.size(); ++i)
        {
            const Sample& w = walls[i];
            if (!(kind < 0 ? w.kind != 2 : w.kind == kind) || w.dist > 10.0f || !clear(w.s) || !straight(w.s)) continue;
            int same = 0;
            for (const Sample& o : walls)
                if (o.side == w.side && std::fabs(o.s - w.s) <= 6.5f && o.kind == w.kind && std::fabs(o.dist - w.dist) < 1.0f) ++same;
            if (same < 5) continue;
            out = w;
            return true;
        }
        return false;
    };
    auto set = [&](size_t k, float s, float lateral, float v, float until) {
        CarState& c = cars_[k];
        c.path = 0;
        c.s = std::max(0.0f, s);
        c.lateral = lateral;
        c.v = v;
        c.latVel = 0.0f;
        c.yawOfs = 0.0f;
        c.scriptUntil = until;
    };
    const float halfW = models_[0].halfW;

    // Hard hit: 30 m/s along, 16 m/s across into the wall at t = 2 s.
    auto impact = [&](size_t car, int kind, const char* role) {
        Sample w;
        if (!findWall(kind, w)) return false;
        const float across = 21.0f, along = 32.0f, pushAt = 2.0f;
        const float reach = std::max(0.2f, w.dist - halfW - 0.2f) / across;
        set(car, w.s - along * (pushAt + reach), 0.0f, along, pushAt + reach + 2.5f);
        EnvTestCar tc;
        tc.car = int(car);
        tc.role = role;
        tc.kind = w.kind;
        tc.site = w.s;
        tc.side = w.side;
        tc.wallOffset = w.dist;
        tc.pushAt = pushAt;
        tc.pushUntil = pushAt + reach + 0.6f;
        tc.pushSpeed = across;
        tc.yaw = std::atan2(across, along) * w.side;
        tc.point = w.point;
        envTestCars_.push_back(tc);
        taken.push_back(w.s);
        return true;
    };
    if (!impact(0, 0, "rail impact")) impact(0, -1, "wall impact");

    // Scrape: an upright wall at a steady distance (within 9 m) for 45 m; 20 m/s, pressed into it from
    // t = 1.5 s to 5 s.
    {
        bool found = false;
        for (size_t i = 0; i < walls.size() && !found; ++i)
        {
            const Sample& w = walls[i];
            if (!clear(w.s) || w.kind == 2 || w.dist > 9.0f) continue;
            int run = 0;
            for (size_t j = i + 1; j < walls.size(); ++j)
            {
                if (walls[j].side != w.side) continue;
                if (walls[j].s > w.s + 48.0f) break;
                if (std::fabs(walls[j].dist - w.dist) > 0.6f) break;
                ++run;
            }
            if (run < 12) continue;
            const float across = 3.5f, along = 20.0f, pushAt = 1.5f;
            const float reach = std::max(0.2f, w.dist - halfW - 0.2f) / across;
            set(1, w.s - along * (pushAt + reach), 0.0f, along, 5.5f);
            EnvTestCar tc;
            tc.car = 1;
            tc.role = "scrape";
            tc.kind = w.kind;
            tc.site = w.s;
            tc.side = w.side;
            tc.wallOffset = w.dist;
            tc.pushAt = pushAt;
            tc.pushUntil = 5.0f;
            tc.pushSpeed = across;
            tc.yaw = 0.06f * w.side;
            tc.point = w.point;
            envTestCars_.push_back(tc);
            taken.push_back(w.s);
            found = true;
        }
    }

    // Grass: a verge of grass 3.5-9.5 m off the line for 70 m, level with the road (0.6 m), no wall in
    // between; 20 m/s, onto
    // it from t = 1 s, sliding a little, then braking to a stop on the grass (from 4.5 s).
    {
        bool found = false;
        for (float s = 80.0f; s < line.length - 120.0f && !found; s += 5.0f)
        {
            if (!clear(s)) continue;
            for (float side : {1.0f, -1.0f})
            {
                for (float off = 3.5f; off <= 9.5f && !found; off += 1.0f)
                {
                    bool ok = true;
                    float groundY = 0.0f;
                    XMFLOAT3 at = {};
                    for (float a = s; a <= s + 70.0f && ok; a += 5.0f)
                    {
                        XMFLOAT3 pos, right;
                        frame(a, pos, right);
                        const XMFLOAT3 p(pos.x + right.x * side * off, pos.y, pos.z + right.z * side * off);
                        float y = 0.0f;
                        ok = env_.SurfaceAt(p.x, p.z, pos.y, &y) == 1 && std::fabs(y - pos.y) < 0.6f;
                        float wy = 0.0f;
                        ok = ok && world_.SurfaceHeight(p.x, p.z, y, wy) && std::fabs(wy - y) < 0.3f;
                        // Even ground under both sides of the car (the suspension on rough verges).
                        for (float dx : {-1.2f, 1.2f})
                        {
                            float ys = 0.0f;
                            const XMFLOAT3 q(p.x + right.x * dx, p.y, p.z + right.z * dx);
                            ok = ok && env_.SurfaceAt(q.x, q.z, y, &ys) == 1 && std::fabs(ys - y) < 0.2f;
                        }
                        const XMFLOAT3 origin(pos.x, pos.y + 0.6f, pos.z);
                        ok = ok && world_.RayWall(origin, XMFLOAT3(right.x * side, 0.0f, right.z * side), off + 1.6f) >= off + 1.5f;
                        if (a == s)
                        {
                            groundY = y;
                            at = p;
                        }
                    }
                    if (!ok) continue;
                    (void)groundY;
                    const float across = 3.0f, along = 20.0f, pushAt = 1.0f;
                    set(2, s - along * pushAt - 10.0f, 0.0f, along, 1e6f); // never driven again: stops on the grass
                    EnvTestCar tc;
                    tc.car = 2;
                    tc.role = "grass";
                    tc.kind = -1;
                    tc.site = s;
                    tc.side = side;
                    tc.wallOffset = off;
                    tc.target = side * off;
                    tc.pushAt = pushAt;
                    tc.pushUntil = 4.5f;
                    tc.pushSpeed = across;
                    tc.yaw = 0.22f * side;
                    tc.point = at;
                    envTestCars_.push_back(tc);
                    taken.push_back(s);
                    found = true;
                }
                if (found) break;
            }
        }
    }

    impact(3, 1, "concrete impact");
    if (cars_.size() > 5)
        if (!impact(4, 2, "fence impact")) impact(4, 3, "post impact");

    std::vector<bool> scripted(cars_.size(), false);
    for (const EnvTestCar& tc : envTestCars_) scripted[size_t(tc.car)] = true;
    for (size_t k = 0; k < cars_.size(); ++k)
        if (!scripted[k] && !cars_[k].external)
        {
            CarState& c = cars_[k];
            c.path = k % paths_.size();
            c.s = 0.0f;
            c.lateral = 0.0f;
            c.v = 0.0f;
            c.scriptUntil = 8.0f;
        }
    if (!onStep) onStep = [this](float dt) { EnvTestStep(dt); };
    else LogWarn("Environment damage test: the step hook is taken (player race): no lateral pushes");
    std::string desc;
    for (const EnvTestCar& tc : envTestCars_)
    {
        char item[240];
        snprintf(item, sizeof(item), "%s%s: car %d at %.0f m (%s, %s side, %.1f m off the line, wall class %s)",
                 desc.empty() ? "" : "; ", tc.role, tc.car, tc.site, tc.kind >= 0 ? "wall" : "verge",
                 tc.side > 0 ? "right" : "left", tc.wallOffset, EnvironmentDamage::KindName(tc.kind));
        desc += item;
    }
    int classes[4] = {};
    for (const Sample& w : walls) ++classes[std::clamp(w.kind, 0, 3)];
    LogInfo("Environment damage test: %zu wall samples along line 0 (rail %d, concrete %d, fence %d, post %d); %s", walls.size(),
            classes[0], classes[1], classes[2], classes[3], desc.empty() ? "no site found" : desc.c_str());
}

void ScreamerScene::EnvTestStep(float dt)
{
    const float now = static_cast<float>(simTime_);
    for (EnvTestCar& tc : envTestCars_)
    {
        if (tc.car < 0 || size_t(tc.car) >= cars_.size()) continue;
        CarState& c = cars_[size_t(tc.car)];
        const bool grass = std::strcmp(tc.role, "grass") == 0;
        if (grass && now >= tc.pushUntil)
        {
            // Brakes to a stop on the grass and stays there (its footprint flattens the grass).
            c.v = std::max(0.0f, c.v - 7.0f * dt);
            c.latVel = 0.0f;
            c.yawRate = 0.0f;
            continue;
        }
        if (now < tc.pushAt || now >= tc.pushUntil) continue;
        if (std::strcmp(tc.role, "scrape") == 0)
        {
            // Pressed into the wall: across at least 1.6 m/s once it got there.
            const float toward = c.latVel * tc.side;
            const float minimum = tc.fired ? 1.6f : tc.pushSpeed;
            if (toward < minimum) c.latVel = tc.side * minimum;
            c.yawOfs = tc.yaw;
            c.yawRate = 0.0f;
            if (std::fabs(c.lateral) > tc.wallOffset - models_[size_t(tc.car) % models_.size()].halfW - 0.3f) tc.fired = true;
        }
        else if (grass)
        {
            const float remaining = tc.target - c.lateral;
            c.latVel = std::fabs(remaining) > 0.15f ? (remaining > 0.0f ? tc.pushSpeed : -tc.pushSpeed) : 0.0f;
            c.yawOfs = std::fabs(remaining) > 0.15f ? tc.yaw : tc.yaw * 0.4f;
            c.yawRate = 0.0f;
        }
        else if (!tc.fired)
        {
            c.latVel = tc.side * tc.pushSpeed;
            c.yawOfs = tc.yaw;
            c.yawRate = 0.0f;
            tc.fired = true;
        }
    }
}

// --env-view: the camera parked at a test site, looking at the wall (or along the grass verge)
// from the road, panning slowly along it (screenshots and videos of the marks, the bent rail, the
// flattened grass).
void ScreamerScene::EnvViewCamera(double t)
{
    const EnvTestCar* site = nullptr;
    for (const EnvTestCar& tc : envTestCars_)
        if (std::strstr(tc.role, envView_.c_str()))
        {
            site = &tc;
            break;
        }
    if (!site || paths_.empty()) return;
    const bool grass = std::strcmp(site->role, "grass") == 0, scrape = std::strcmp(site->role, "scrape") == 0;
    const PathFrame f = SamplePath(paths_[0], site->site + (grass ? 30.0f : (scrape ? 24.0f : 0.0f)));
    const XMVECTOR up = XMVectorSet(0, 1, 0, 0);
    const XMVECTOR fwd = XMVector3Normalize(XMVectorSetY(XMLoadFloat3(&f.fwdFlat), 0.0f));
    const XMVECTOR side = XMVectorScale(XMVector3Normalize(XMVector3Cross(up, fwd)), site->side); // towards the site
    const XMVECTOR point = XMLoadFloat3(&f.pos) + XMVectorScale(side, site->wallOffset);
    const float drift = 0.12f * static_cast<float>(t);
    XMVECTOR eye, target;
    if (grass)
    {
        eye = point - XMVectorScale(side, 7.0f) + XMVectorScale(up, 3.2f) + XMVectorScale(fwd, -6.0f + drift);
        target = point + XMVectorScale(fwd, 4.0f) + XMVectorScale(up, 0.1f);
    }
    else
    {
        eye = point - XMVectorScale(side, 5.5f) + XMVectorScale(up, 1.5f) + XMVectorScale(fwd, -3.5f + drift);
        target = point + XMVectorScale(up, 0.6f) + XMVectorScale(fwd, 0.8f);
    }
    XMStoreFloat3(&camera_.eye, eye);
    XMStoreFloat3(&camera_.target, target);
    camera_.up = XMFLOAT3(0.0f, 1.0f, 0.0f);
    camera_.fovY = 55.0f * 3.14159265f / 180.0f;
}
void ScreamerScene::FinishEnvDamage()
{
    if (!envEnabled_ || !env_.Prepared()) return;
    const EnvironmentDamage::Counters& s = env_.Stats();
    const EnvironmentDamage::TrampleStats tr = env_.Trample();
    char line[1600];
    snprintf(line, sizeof(line),
             "Environment damage: %llu frames, update %.3f ms per frame on average, worst %.3f ms; %llu contacts in "
             "(%llu impacts, %llu merged steps, %llu scraping contacts, %llu without a wall face); marks: %llu scrape "
             "segments, %llu impact marks, %llu mud segments (now %u wall marks, %u mud of %u + %u); patches: %llu made "
             "(rail %llu, concrete %llu, fence %llu, post %llu), %llu merges, %llu reused, %llu over budget, %llu skipped, "
             "%u active, largest %u triangles, build %.2f ms avg / %.2f max, %llu record rebuilds (%.3f ms each); "
             "originals hidden %llu, restored %llu, seam edges with the track %llu, neighbours joined %llu, seams still moving %llu (%.4f m); max severity %.1f m/s, deepest bend %.3f m, largest lean %.2f rad; "
             "debris %llu chunks (%u now); trample: %u blocks of %u, %u cells flattened >= 25%% (%.1f m^2), %u >= 60%% "
             "(%.1f m^2), %u muddy; %llu tyre stamps, %llu car footprints, %llu under debris, %llu evictions, %llu decay steps; "
             "%llu buffer edits",
             (unsigned long long)s.frames, s.frames ? s.updateMs / double(s.frames) : 0.0, s.maxUpdateMs,
             (unsigned long long)s.contacts, (unsigned long long)s.impacts, (unsigned long long)s.merged,
             (unsigned long long)s.scrapeContacts, (unsigned long long)s.wallMisses, (unsigned long long)s.scrapeMarks,
             (unsigned long long)s.impactMarks, (unsigned long long)s.mudMarks, env_.MarkCount(), env_.MudCount(),
             EnvironmentDamage::kMarkCapacity, EnvironmentDamage::kMudCapacity, (unsigned long long)s.patches,
             (unsigned long long)s.patchKind[0], (unsigned long long)s.patchKind[1], (unsigned long long)s.patchKind[2],
             (unsigned long long)s.patchKind[3], (unsigned long long)s.patchMerges, (unsigned long long)s.patchReuses,
             (unsigned long long)s.patchBudget, (unsigned long long)s.patchSkipped, env_.ActivePatches(),
             s.maxPatchTriangles, s.patches ? s.patchBuildMs / double(s.patches) : 0.0, s.maxPatchBuildMs,
             (unsigned long long)s.rebuilds, s.rebuilds ? s.rebuildMs / double(s.rebuilds) : 0.0,
             (unsigned long long)s.hiddenTriangles, (unsigned long long)s.restoredTriangles,
             (unsigned long long)s.seamEdges, (unsigned long long)s.seamTriangles, (unsigned long long)s.seamsLeft, s.maxSeamGap,
             s.maxSeverity, s.maxDepth,
             s.maxLean, (unsigned long long)s.debris, env_.DebrisActive(), tr.blocks, EnvironmentDamage::kTrampleBlocks,
             tr.flattened, tr.area, tr.strong, tr.strongArea, tr.mud, (unsigned long long)s.trampleStamps,
             (unsigned long long)s.restStamps, (unsigned long long)s.debrisStamps, (unsigned long long)s.trampleEvictions,
             (unsigned long long)s.decaySteps, (unsigned long long)s.edits);
    LogInfo("%s", line);
    LogInfo("Environment damage: scene hook %.3f ms per frame on average (with the deform set sync), worst %.3f ms",
            envFrames_ ? envMs_ / double(envFrames_) : 0.0, envMaxMs_);
    std::string report = "\n[end] ";
    report += line;
    report += "\n";
    report += env_.Describe();

    if (envTest_ && envTime_ < 8.0)
        LogInfo("Environment damage test: checks skipped (%.1f s simulated, the scripted events need 8 s)", envTime_);
    if (envTest_ && envTime_ >= 8.0)
    {
        // What each scripted car left behind.
        int fails = 0;
        auto check = [&](bool ok, const std::string& what) {
            char l[400];
            snprintf(l, sizeof(l), "  [%s] %s", ok ? "PASS" : "FAIL", what.c_str());
            LogInfo("%s", l);
            report += l;
            report += "\n";
            fails += ok ? 0 : 1;
        };
        if (envTestCars_.empty()) check(false, "test sites found on line 0");
        for (const EnvTestCar& tc : envTestCars_)
        {
            char what[300];
            if (std::strcmp(tc.role, "scrape") == 0)
            {
                const uint32_t marks = env_.ScrapeMarksOf(uint32_t(tc.car));
                snprintf(what, sizeof(what), "scrape (car %d): %u scrape mark segments along the %s wall (>= 15)", tc.car,
                         marks, EnvironmentDamage::KindName(tc.kind));
                check(marks >= 15, what);
            }
            else if (std::strcmp(tc.role, "grass") == 0)
            {
                snprintf(what, sizeof(what),
                         "grass (car 2): %.1f m^2 of grass flattened >= 25%% (>= 6), %llu mud segments in total (>= 20)", tr.area,
                         (unsigned long long)s.mudMarks);
                check(tr.area >= 6.0 && s.mudMarks >= 20, what);
            }
            else
            {
                float disp = 0.0f;
                const int kind = env_.PatchKindOf(uint32_t(tc.car), &disp);
                snprintf(what, sizeof(what), "%s (car %d): patch %s (site class %s), largest displacement %.3f m (>= %.2f)",
                         tc.role, tc.car, EnvironmentDamage::KindName(kind), EnvironmentDamage::KindName(tc.kind), disp,
                         tc.kind == 1 ? 0.015 : 0.04);
                check(kind >= 0 && disp >= (tc.kind == 1 ? 0.015f : 0.04f), what);
            }
        }
        check(s.hiddenTriangles > 0 && s.edits > 0, "originals hidden under the patches (index edits for the renderer)");
        {
            char what[200];
            snprintf(what, sizeof(what), "no seam between a patch and the track moves (%llu neighbours joined, %llu left, %.4f m)",
                     (unsigned long long)s.seamTriangles, (unsigned long long)s.seamsLeft, s.maxSeamGap);
            check(s.seamsLeft == 0, what);
        }
        envTestFailed_ = fails > 0;
        LogInfo("Environment damage test: %s (%d failed)", fails ? "FAILED" : "all passed", fails);
    }
    if (envDump_.empty()) return;
    DumpEnv("end");
    AppendText(envDump_ + L"\\env_damage_report.txt", report);
    for (const EnvironmentDamage::Image& im : env_.TramplePreviews())
    {
        const std::wstring name = envDump_ + (im.caption.rfind("trample overview", 0) == 0 ? L"\\trample_overview.png" : L"\\trample_closeup.png");
        if (!Renderer::WritePng(name, im.rgba, im.width, im.height))
            LogWarn("Environment damage: cannot write %s", WideToUtf8(name).c_str());
        else
            AppendText(envDump_ + L"\\env_damage_report.txt", WideToUtf8(name) + ": " + im.caption + "\n");
    }
}
