// Car damage hooks of ScreamerScene (src/Damage.* holds the damage model): mesh preparation at
// the first Update, contacts -> damage every Update, the cars' draws (deformed bodies and lamps,
// bent wheels, lost hub discs), the debris draws and engine smoke; headless dumps and statistics.

#include "ScreamerScene.h"
#include "WheelArch.h"

#include <cmath>
#include <cwchar>
#include <fstream>
#include <type_traits>
#include <utility>

using namespace DirectX;

namespace
{
// Contacts of the scene when it reports them (ScreamerScene::Contacts(), added by feat/physics),
// none otherwise. Detected at compile time: this file needs no change when physics is merged.
template <class S, class = void>
struct DamageSceneHasContacts : std::false_type
{
};
template <class S>
struct DamageSceneHasContacts<S, std::void_t<decltype(std::declval<const S&>().Contacts())>> : std::true_type
{
};

// How far a tilted tyre must rise for its lowest point to stay where the untilted tyre's is (the
// bottom of its ring, one radius under the centre): the ring (radius r, tread x0..x1 across the
// axle, wheel coordinates) sampled over its lower half, turned by the tilt (row vectors).
float TiltLift(FXMMATRIX tilt, float r, float x0, float x1)
{
    float low = -r;
    for (float x : {x0, 0.5f * (x0 + x1), x1})
        for (int a = -12; a <= 12; ++a)
        {
            const float ang = float(a) * (XM_PIDIV2 / 12.0f);
            const XMVECTOR p = XMVector3TransformCoord(XMVectorSet(x, -r * std::cos(ang), r * std::sin(ang), 1.0f), tilt);
            low = std::min(low, XMVectorGetY(p));
        }
    return -r - low;
}

template <class S>
const std::vector<ContactEvent>* DamageContactsOf(const S& scene)
{
    if constexpr (DamageSceneHasContacts<S>::value)
    {
        return &scene.Contacts();
    }
    else
    {
        (void)scene;
        return nullptr;
    }
}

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
} // namespace

const DeformSet* ScreamerScene::Deformations() const
{
    if (deformCombined_) return &deformAll_; // with the environment's wall patches (ScreamerEnvDamage.cpp)
    return damage_.Ready() ? &damage_.Deformations() : nullptr;
}

void ScreamerScene::ConfigureDamage(bool enabled, bool test, const std::wstring& dumpDir)
{
    damageEnabled_ = enabled;
    damageTest_ = enabled && test;
    damageDump_ = enabled ? dumpDir : std::wstring();
    if (!damageDump_.empty())
    {
        CreateDirectoryW(damageDump_.c_str(), nullptr);
        std::ofstream(damageDump_ + L"\\damage_report.txt", std::ios::binary | std::ios::trunc)
            << "OpenScreamer RTX car damage report" << (damageTest_ ? " (--damage-test)" : "") << "\n";
    }
    LogInfo("Car damage %s%s", enabled ? "on" : "off (--no-damage)", damageTest_ ? ", scripted impacts (--damage-test)" : "");
}

void ScreamerScene::RepairDamage()
{
    if (!damage_.Ready()) return;
    damage_.RepairAll();
    LogInfo("Car damage: all cars repaired");
}

// CollisionWorld stays at the scene boundary. The standalone damage
// tests can supply a moving surface without loading a track or renderer.
void CarDamage::UseDebrisCourse(const CollisionWorld& course)
{
    DebrisWorld query;
    query.context = &course;
    query.road = [](const void* ctx, XMFLOAT3 p, float y, DebrisSurface& result) {
        const auto& world = *static_cast<const CollisionWorld*>(ctx);
        result.point = p;
        return world.SurfaceHeight(p.x, p.z, y, result.point.y, &result.normal);
    };
    query.wall = [](const void* ctx, XMFLOAT3 from, XMFLOAT3 to, float radius, DebrisSurface& result) {
        const auto& world = *static_cast<const CollisionWorld*>(ctx);
        const XMVECTOR a = XMLoadFloat3(&from), b = XMLoadFloat3(&to);
        const XMVECTOR path = b - a;
        const float distance = XMVectorGetX(XMVector3Length(path));
        if (distance < 1e-5f) return false;
        // Intersect the motion segment before testing the end position.
        // Querying only the end could miss a thin barrier.
        XMFLOAT3 direction;
        XMStoreFloat3(&direction, path / distance);
        const float hit = world.RayWall(from, direction, distance + radius);
        if (hit >= distance + radius) return false;
        const XMVECTOR point = a + XMLoadFloat3(&direction) * hit;
        XMStoreFloat3(&result.point, point);
        XMStoreFloat3(&result.normal, -XMLoadFloat3(&direction));
        // Recover the barrier normal at the strike for a glancing rebound.
        CollisionWorld::Box probe{};
        probe.right = {1, 0, 0};
        probe.up = {0, 1, 0};
        probe.fwd = {0, 0, 1};
        probe.halfW = probe.halfL = 0.04f;
        probe.clearance = 0;
        probe.height = 0.08f;
        XMStoreFloat3(&probe.base, point - XMLoadFloat3(&direction) * 0.01f - XMVectorSet(0, 0.04f, 0, 0));
        std::vector<uint32_t> candidates;
        world.GatherWalls(probe, 0, candidates);
        CollisionWorld::WallContact wall;
        if (world.DeepestWallContact(probe, candidates, wall) &&
            XMVectorGetX(XMVector3Dot(XMLoadFloat3(&wall.dir), path)) < 0)
            result.normal = wall.dir;
        return true;
    };
    SetDebrisWorld(query);
}

void ScreamerScene::FillDamageHubs(size_t car, DamageCarPose& pose, XMFLOAT2 wheelRates) const
{
    pose.hubs = {};
    if (car >= cars_.size() || models_.empty()) return;
    const auto& model = models_[car % models_.size()];
    if (model.wheels.size() > pose.hubs.size()) return;
    const auto& state = cars_[car];
    const XMMATRIX face = carFacing_ < 0 ? XMMatrixRotationY(XM_PI) : XMMatrixIdentity();
    const XMMATRIX chassis = XMMatrixInverse(nullptr, BodyLocal(car)) * XMLoadFloat4x4(&pose.body);
    // Reconstruct the wheel presentation at this fixed simulation step.
    // The last rendered draws could be several physics steps behind.
    std::array<DrawItem, 9> items{};
    items[0].world = pose.body;
    for (size_t w = 0; w < model.wheels.size(); ++w)
    {
        const auto& wheel = model.wheels[w];
        const float spin = wheel.spins ? (wheel.front ? state.spinFront : state.spinRear) : 0;
        const XMMATRIX local = XMMatrixRotationX(spin) * XMMatrixRotationY(wheel.front ? state.steer : 0) *
                               XMMatrixTranslation(wheel.offset.x, WheelHeight(car, w), wheel.offset.z);
        XMStoreFloat4x4(&items[w + 1].world, local * face * chassis);
    }
    wheelArch::Present(items.data(), model, true, world_);
    const auto* suspension = suspModels_.empty() ? nullptr : &suspModels_[car % suspModels_.size()];
    for (size_t w = 0; w < model.wheels.size(); ++w)
    {
        const auto& wheel = model.wheels[w];
        if (!wheel.spins || wheel.smoke || damage_.HubDetached(car, w)) continue;
        const auto& item = items[w + 1];
        const float spin = wheel.front ? state.spinFront : state.spinRear;
        const int corner = suspension && w < suspension->wheelCorner.size() ? suspension->wheelCorner[w] : -1;
        float lift = 0;
        if (corner >= 0)
        {
            const auto& cq = suspension->corner[corner];
            if (cq.tyre >= 0)
            {
                const XMMATRIX tilt = damage_.WheelTilt(car, size_t(cq.tyre), 0);
                if (!XMMatrixIsIdentity(tilt)) lift = TiltLift(tilt, cq.radius, cq.x0, cq.x1);
            }
        }
        auto& hub = pose.hubs[w];
        const XMMATRIX matrix = XMMatrixRotationX(spin) * damage_.WheelTilt(car, w, spin) *
                                XMMatrixTranslation(0, lift, 0) * XMMatrixRotationX(-spin) * XMLoadFloat4x4(&item.world);
        XMStoreFloat4x4(&hub.world, matrix * XMMatrixTranslationFromVector(XMLoadFloat3(&item.wheelShift)));
        hub.rate = wheel.front ? wheelRates.x : wheelRates.y;
        hub.valid = true;
    }
}

void ScreamerScene::PrepareDamage()
{
    damagePrepared_ = true;
    if (!damageEnabled_ || models_.empty() || cars_.empty() || carDrawStart_.size() < cars_.size()) return;
    const double start = NowMs();

    std::vector<DamageModelDesc> descs(models_.size());
    for (size_t k = 0; k < models_.size(); ++k)
    {
        descs[k].body = models_[k].body;
        descs[k].glass = models_[k].glass; // right after the body: one shell for the damage model
        descs[k].lamps = models_[k].lamps;
        if (damage_.Destruction())
        {
            for (const auto& lens : models_[k].heads) descs[k].lenses.push_back({lens.pos, lens.size, false});
            if (models_[k].lampKind != 5)
                for (const auto& lens : models_[k].rears) descs[k].lenses.push_back({lens.pos, lens.size, true});
        }
        for (const Wheel& w : models_[k].wheels) descs[k].wheels.push_back({w.mesh, w.offset, w.spins});
    }
    damage_.Prepare(vertices_, indices_, descs, atlas_, atlasW_, atlasH_);
    const double prepared = NowMs();
    for (size_t k = 0; k < models_.size(); ++k)
    {
        models_[k].body = descs[k].body;
        if (descs[k].body.indexCount > 0) models_[k].glass = descs[k].glass;
        models_[k].lamps = descs[k].lamps;
    }
    std::vector<std::vector<XMFLOAT3>> lines;
    for (const Path& p : paths_) lines.push_back(p.points);
    damage_.SetGround(lines);
    const double grounded = NowMs();
    damage_.SetCars(cars_.size());
    if (damage_.Destruction() && !world_.Empty()) damage_.UseDebrisCourse(world_);
    LogInfo("Car damage: meshes %.1f ms, ground grid %.1f ms, records %.1f ms", prepared - start, grounded - prepared,
            NowMs() - grounded);

    // The cars' draws were created with the original ranges: point them to the new ones (the
    // lamp loop already uses the new counts).
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const CarModel& m = models_[k % models_.size()];
        draws_[carDrawStart_[k]].mesh = m.body;
        if (k < glassDraw_.size()) draws_[glassDraw_[k]].mesh = m.glass; // the glass draw (feat/cockpit)
        if (m.lamps.indexCount > 0)
        {
            DrawItem& lamps = draws_[carDrawStart_[k] + 1 + m.wheels.size()];
            lamps.mesh.indexStart = m.lamps.indexStart;
            lamps.mesh.indexCount = lamps.mesh.indexCount > 0 ? m.lamps.indexCount : 0;
        }
    }

    // Debris pool: hidden draw items after everything else.
    debrisDrawStart_ = draws_.size();
    DrawItem hidden = {};
    XMStoreFloat4x4(&hidden.world, XMMatrixIdentity());
    hidden.prevWorld = hidden.world;
    hidden.tint = XMFLOAT4(1, 1, 1, 1);
    hidden.deform = CarDamage::kNone;
    draws_.resize(draws_.size() + damage_.DebrisSlots(), hidden);
    damagePrevPos_ = carPositions_;
    LogInfo("Car damage ready: %zu cars, %zu deform records (%.1f MB), %zu debris slots, prepared in %.1f ms",
            cars_.size(), damage_.Deformations().vertices.size(),
            damage_.Deformations().vertices.size() * sizeof(DeformVertex) / 1048576.0, damage_.DebrisSlots(),
            NowMs() - start);

    if (!damageDump_.empty())
    {
        std::string report = "\nTessellation (conforming midpoint split, edges <= 0.24 m)\n";
        std::ofstream csv(damageDump_ + L"\\tessellation.csv", std::ios::binary | std::ios::trunc);
        csv << "model,body_tris_before,body_tris_after,lamp_tris_before,lamp_tris_after,vertices,polygons,lamp_units,"
               "glass_vertices,lamp_vertices,open_edges_before,open_length_before,open_edges_after,open_length_after,"
               "nonmanifold_before,nonmanifold_after,max_edge_before,max_edge_after,size_x,size_y,size_z\n";
        for (size_t k = 0; k < damage_.ModelCount(); ++k)
        {
            const DamageModelStats& s = damage_.ModelStats(k);
            char line[640];
            snprintf(line, sizeof(line), "%zu,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%.4f,%u,%.4f,%u,%u,%.3f,%.3f,%.3f,%.3f,%.3f\n", k,
                     s.bodyTrisBefore, s.bodyTrisAfter, s.lampTrisBefore, s.lampTrisAfter, s.vertices, s.polygons,
                     s.lampUnits, s.glassVertices, s.lampVertices, s.openEdgesBefore, s.openLengthBefore,
                     s.openEdgesAfter, s.openLengthAfter, s.nonManifoldBefore, s.nonManifoldAfter, s.maxEdgeBefore,
                     s.maxEdgeAfter, s.hi.x - s.lo.x, s.hi.y - s.lo.y, s.hi.z - s.lo.z);
            csv << line;
            snprintf(line, sizeof(line),
                     "  model %zu: body %u -> %u triangles, lamps %u -> %u, %u records per car, %u polygons, %u lamp "
                     "units, %u glass vertices; open edges %u (%.3f m) -> %u (%.3f m), non-manifold %u -> %u\n",
                     k, s.bodyTrisBefore, s.bodyTrisAfter, s.lampTrisBefore, s.lampTrisAfter, s.vertices, s.polygons,
                     s.lampUnits, s.glassVertices, s.openEdgesBefore, s.openLengthBefore, s.openEdgesAfter,
                     s.openLengthAfter, s.nonManifoldBefore, s.nonManifoldAfter);
            report += line;
        }
        AppendText(damageDump_ + L"\\damage_report.txt", report);
        // Rest shape of every model (the first car of each, still undamaged).
        for (size_t k = 0; k < models_.size() && k < cars_.size(); ++k)
            DumpDamage(L"rest_model" + std::to_wstring(k) + L".ply", k, "rest");
    }
}

void ScreamerScene::DumpDamage(const std::wstring& name, size_t car, const std::string& label)
{
    char comment[160];
    snprintf(comment, sizeof(comment), "%s t %.3f", label.c_str(), damageTime_ < 0.0 ? 0.0 : damageTime_);
    if (!damage_.DumpCar(car, damageDump_ + L"\\" + name, comment))
        LogWarn("Car damage: cannot write %s", WideToUtf8(damageDump_ + L"\\" + name).c_str());
}

void ScreamerScene::UpdateDamage(double t)
{
    if (!damagePrepared_) PrepareDamage();
    if (!damage_.Ready()) return;
    const double start = NowMs();
    const size_t cars = cars_.size();
    if (t < damageTime_ - 1e-6)
    {
        damage_.RepairAll(); // time went back: the race was re-simulated from the start
        damageCheckpoint_ = 0;
        damageTime_ = -1.0;
    }
    const double dt = damageTime_ < 0.0 ? 0.0 : t - damageTime_;
    if (repairAt_ >= 0.0 && damageTime_ < repairAt_ && t >= repairAt_) RepairDamage(); // --repair-at (Backspace)

    // Poses as drawn this update; velocities from the motion since the last one.
    damagePoses_.resize(cars);
    if (damagePrevPos_.size() != cars) damagePrevPos_ = carPositions_;
    for (size_t k = 0; k < cars; ++k)
    {
        damagePoses_[k].body = draws_[carDrawStart_[k]].world;
        const XMFLOAT3& p = carPositions_[k];
        const XMFLOAT3& q = damagePrevPos_[k];
        damagePoses_[k].velocity = (dt > 1e-6 && dt < 0.5)
                                       ? XMFLOAT3(float((p.x - q.x) / dt), float((p.y - q.y) / dt), float((p.z - q.z) / dt))
                                       : XMFLOAT3(0, 0, 0);
        // Moved to another place (course mode: a leg's placement for the player's route), not
        // driven: no velocity for the smoke and the contact points.
        const XMFLOAT3& u = damagePoses_[k].velocity;
        if (u.x * u.x + u.y * u.y + u.z * u.z > 150.0f * 150.0f) damagePoses_[k].velocity = XMFLOAT3(0, 0, 0);
    }
    damagePrevPos_ = carPositions_;

    if (!damage_.Destruction())
    {
        damageEvents_.clear();
        if (const std::vector<ContactEvent>* contacts = DamageContactsOf(*this))
        {
            // Contacts happened during this update's simulation steps; the cars moved on since:
            // move the points by half a frame of motion so they land where they were on the car.
            damageEvents_ = *contacts;
            for (ContactEvent& e : damageEvents_)
                if (e.carA < cars)
                {
                    const XMFLOAT3& v = damagePoses_[e.carA].velocity;
                    e.position.x += float(v.x * dt * 0.5);
                    e.position.y += float(v.y * dt * 0.5);
                    e.position.z += float(v.z * dt * 0.5);
                }
            damageContacts_ += damageEvents_.size();
        }
        if (damageTest_) damage_.TestEvents(damageTime_, t, followCar_, damagePoses_, damageEvents_);
        damage_.Apply(damageEvents_, damagePoses_, t);
        if (!mirrorContacts_.empty())
            damage_.Apply(mirrorContacts_, damagePoses_, t, CarDamage::ContactScope::MirrorsOnly);
        damage_.Update(t, damagePoses_);
    }
    UpdateScorch(t); // jet scorch: the Bullet's exhaust on the cars behind it (ScreamerScorch.cpp)

    // Draws: deformed body and lamps, bent wheels (camber, wobble), hub discs gone, debris.
    for (size_t k = 0; k < cars; ++k)
    {
        const CarModel& m = models_[k % models_.size()];
        const CarState& c = cars_[k];
        const uint32_t inst = damage_.DeformIndex(k);
        const size_t d = carDrawStart_[k];
        draws_[d].deform = inst;
        // Bent wheels turn about the wheel centre, the original part's pivot near one sidewall: the
        // far edge of the tread went below the road the suspension stands the tyre on (round 2:
        // tyre depth p99 1-6 mm after impacts, single tyres 14-35 mm). Each corner's tilted tyre is
        // raised until its lowest point is the untilted tyre's (on the road: physics' per-wheel
        // height), and the corner's hub disc with it.
        float cornerLift[4] = {0.0f, 0.0f, 0.0f, 0.0f};
        const SuspensionModel* sm = suspModels_.empty() ? nullptr : &suspModels_[k % suspModels_.size()];
        if (inst != CarDamage::kNone && sm)
            for (int q = 0; q < 4; ++q)
            {
                const SuspensionCorner& cq = sm->corner[q];
                if (cq.tyre < 0) continue;
                const XMMATRIX tilt = damage_.WheelTilt(k, size_t(cq.tyre), 0.0f); // tyres steer, they do not spin
                if (!XMMatrixIsIdentity(tilt)) cornerLift[q] = TiltLift(tilt, cq.radius, cq.x0, cq.x1);
            }
        for (size_t w = 0; w < m.wheels.size(); ++w)
        {
            const Wheel& wh = m.wheels[w];
            DrawItem& wheel = draws_[d + 1 + w];
            wheel.mesh.indexCount = damage_.HubDetached(k, w) ? 0 : wh.mesh.indexCount;
            if (inst == CarDamage::kNone) continue;
            const float spin = !wh.spins ? 0.0f : (wh.front ? c.spinFront : c.spinRear);
            const XMMATRIX tilt = damage_.WheelTilt(k, w, spin);
            const int corner = sm && w < sm->wheelCorner.size() ? sm->wheelCorner[w] : -1;
            const float lift = corner >= 0 ? cornerLift[corner] : 0.0f;
            if (XMMatrixIsIdentity(tilt) && lift == 0.0f) continue;
            // The wheel matrix is spin * steer * offset * chassis: the tilt goes after the spin, the
            // lift (wheel frame = chassis up) after the tilt.
            XMStoreFloat4x4(&wheel.world, XMMatrixRotationX(spin) * tilt * XMMatrixTranslation(0.0f, lift, 0.0f) *
                                              XMMatrixRotationX(-spin) * XMLoadFloat4x4(&wheel.world));
        }
        if (m.lamps.indexCount > 0) draws_[d + 1 + m.wheels.size()].deform = inst;
        if (k < glassDraw_.size()) draws_[glassDraw_[k]].deform = inst; // glass: same shell, same dents
    }
    damage_.FillDebris(&draws_[debrisDrawStart_]);
    const size_t emittersBefore = emitters_.size();
    damage_.EmitSmoke(damagePoses_, emitters_);
    damageSmokers_ = emitters_.size() - emittersBefore;

    const double ms = NowMs() - start;
    damageMs_ += ms;
    damageMaxMs_ = std::max(damageMaxMs_, ms);
    ++damageFrames_;
    damageTime_ = t;

    // Headless checks: the followed car once each scripted impact has settled.
    if (!damageDump_.empty() && damageTest_)
    {
        const auto checkpoints = CarDamage::TestCheckpoints();
        while (damageCheckpoint_ < checkpoints.size() && t >= checkpoints[damageCheckpoint_].first)
        {
            const auto& cp = checkpoints[damageCheckpoint_];
            const size_t car = std::min(followCar_, cars - 1);
            wchar_t name[96];
            swprintf_s(name, L"car%zu_%zu_%hs.ply", car, damageCheckpoint_ + 1, cp.second.c_str());
            DumpDamage(name, car, cp.second);
            char head[128];
            snprintf(head, sizeof(head), "\n[%.2f s] after the %s impact\n", t, cp.second.c_str());
            AppendText(damageDump_ + L"\\damage_report.txt", head + damage_.Describe(car) + damage_.DescribeDebris());
            ++damageCheckpoint_;
        }
    }
}

void ScreamerScene::FinishDamage()
{
    if (!damage_.Ready()) return;
    const CarDamage::Counters& s = damage_.Stats();
    char line[1024];
    snprintf(line, sizeof(line),
             "Car damage: %llu frames, update %.3f ms per frame on average, worst frame %.3f ms; %llu contacts in, "
             "%llu impacts (%llu merged into a dent), %llu scrapes, %llu ignored; %llu record rebuilds (%.3f ms each, "
             "max %.3f ms), %llu settles, folds evened out %llu, left %llu; lamps broken %llu, hub discs off %llu, "
             "panels torn %llu; max severity %.1f m/s, max dent %.3f m; debris now %zu, smoking cars %zu",
             static_cast<unsigned long long>(damageFrames_), damageFrames_ ? damageMs_ / damageFrames_ : 0.0, damageMaxMs_,
             static_cast<unsigned long long>(damageContacts_), static_cast<unsigned long long>(s.impacts),
             static_cast<unsigned long long>(s.merged), static_cast<unsigned long long>(s.scrapes),
             static_cast<unsigned long long>(s.ignored), static_cast<unsigned long long>(s.rebuilds),
             s.rebuilds ? s.rebuildMs / s.rebuilds : 0.0, s.maxRebuildMs, static_cast<unsigned long long>(s.settles),
             static_cast<unsigned long long>(s.foldsRelaxed), static_cast<unsigned long long>(s.foldsLeft),
             static_cast<unsigned long long>(s.lampsBroken), static_cast<unsigned long long>(s.hubsOff),
             static_cast<unsigned long long>(s.panelsTorn), s.maxSeverity, s.maxDepth, damage_.DebrisCount(),
             damageSmokers_);
    LogInfo("%s", line);
    const std::string scorch = ScorchSummary(); // jet scorch statistics per car (ScreamerScorch.cpp)
    for (size_t a = 0, b; a < scorch.size(); a = b + 1)
    {
        b = scorch.find('\n', a);
        if (b == std::string::npos) b = scorch.size();
        if (b > a) LogInfo("%s", scorch.substr(a, b - a).c_str());
    }
    if (damageDump_.empty()) return;

    std::string report = "\n[end] ";
    report += line;
    report += "\n";
    report += scorch;
    size_t damaged = 0;
    for (size_t k = 0; k < damage_.CarCount(); ++k)
    {
        report += damage_.Describe(k);
        if (damage_.DeformIndex(k) != CarDamage::kNone) ++damaged;
        DumpDamage(L"car" + std::to_wstring(k) + L"_end.ply", k, "end");
    }
    report += damage_.DescribeDebris();
    // Cost of re-deforming 8 damaged cars in one frame (all their dents growing at once), and of
    // all damaged cars.
    const double eight = damage_.BenchmarkRebuild(8, 50);
    const double all = damage_.BenchmarkRebuild(damage_.CarCount(), 50);
    snprintf(line, sizeof(line),
             "\nBenchmark: re-deforming the first 8 cars in one frame %.3f ms, all %zu damaged cars %.3f ms (mean of 50)\n",
             eight, damaged, all);
    report += line;
    LogInfo("%s", line + 1);
    AppendText(damageDump_ + L"\\damage_report.txt", report);
}
