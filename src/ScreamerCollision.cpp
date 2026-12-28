// Collisions of ScreamerScene's cars (car-car and car-environment): the collision footprints,
// the chassis placed on the road surface, the contact pass in substeps with its events
// (Contacts()), the room to the walls for the AI, and the --crash-test scenario. The driving
// itself (ScreamerScene::Step) stays the kinematic racing-line model.
#include "ScreamerScene.h"
#include "S1RivalLine.h"

#include <cmath>
#include <cstring>
#include <string>

using namespace DirectX;

namespace
{
// Heading of a car moving across the road at latRate while driving at v (rad, + = right; below
// 8 m/s the racing-line model's sideways moves are not all steering).
float SteerYaw(float v, float latRate)
{
    const float yaw = std::atan(latRate / std::max(std::fabs(v), 8.0f));
    return std::max(-0.35f, std::min(0.35f, yaw));
}
constexpr float kKmhPerMs = 256.0f * 340.0f / 21000.0f; // as ScreamerScene.cpp (HUD speed)
// Collisions.
constexpr float kRoomStep = 2.0f;        // wall room table spacing along the racing lines (m)
constexpr float kRoomMax = 8.0f;         // rays to the walls are this long (m)
constexpr float kWallMargin = 0.35f;     // the AI keeps this far from the walls (m)
constexpr float kMaxSubstepMove = 0.35f; // longest travel of a car per collision substep (m)
constexpr float kMaxRebound = 6.0f;      // fastest a car rolls back after a frontal hit (m/s)
} // namespace

ScreamerScene::~ScreamerScene()
{
    if (trace_ && std::fclose(trace_) != 0) LogError("Failed to finish the physics trace");
    if (physicsFrames_ > 0)
        LogInfo("Physics: %.3f ms per frame on average, contact pass %.3f ms, suspension %.3f ms (%llu frames, %llu "
                "steps, %llu substeps); %s",
                Ms(physicsTicks_) / double(physicsFrames_), Ms(contactTicks_) / double(physicsFrames_),
                Ms(suspTicks_) / double(physicsFrames_),
                static_cast<unsigned long long>(physicsFrames_), static_cast<unsigned long long>(physicsSteps_),
                static_cast<unsigned long long>(physicsSubsteps_), ContactSummary(totalContacts_).c_str());
    if (physicsFrames_ > 0)
        LogInfo("Road layers: %llu wheel placements took the layer of their racing line (another layer was nearer "
                "the last plane)", static_cast<unsigned long long>(lineLayerPlacements_));
}

double ScreamerScene::Ms(int64_t ticks) const
{
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    return double(ticks) * 1000.0 / double(freq.QuadPart);
}

// Contacts of all cars during the followed car's last lap, and the physics cost so far.
void ScreamerScene::LogLapContacts()
{
    LogInfo("During the lap (all cars): %s; physics %.3f ms per frame, contact pass %.3f ms",
            ContactSummary(lapContacts_).c_str(), Ms(physicsTicks_) / double(std::max<uint64_t>(physicsFrames_, 1)),
            Ms(contactTicks_) / double(std::max<uint64_t>(physicsFrames_, 1)));
    for (uint32_t& n : lapContacts_) n = 0;
}

// What a contact leaves on the racing-line state settles: the tyres stop a sideways slide, the
// driver catches the yaw (a damped spring back to the line's heading); a car turned across its
// path scrubs speed. Before the driver takes over (crash test) the car slides freely, but its
// tyres still resist spinning (a yaw kick no longer turns it all the way to the 92 deg stop,
// where the spin used to end in one step), and near that stop the spin is braked hard.
void ScreamerScene::SettleContact(CarState& c, float dt, bool driven)
{
    constexpr float kSlideDecel = 9.0f;                 // m/s^2, tyres sliding sideways
    constexpr float kYawSpring = 14.0f, kYawDamp = 6.5f; // 1/s^2, 1/s
    constexpr float kYawDampFree = 1.5f;                // 1/s, rolling without a driver
    constexpr float kYawSoft = 1.2f, kYawDampEnd = 12.0f; // rad, 1/s: towards the 1.6 rad stop
    constexpr float kScrub = 6.0f;                      // m/s^2 when fully sideways
    if (driven)
    {
        const float dec = kSlideDecel * dt;
        c.latVel = std::fabs(c.latVel) <= dec ? 0.0f : c.latVel - (c.latVel > 0.0f ? dec : -dec);
        c.yawRate += (-kYawSpring * c.yawOfs - kYawDamp * c.yawRate) * dt;
    }
    else if (!physicsLegacy_)
    {
        c.yawRate *= std::exp(-kYawDampFree * dt);
    }
    if (!physicsLegacy_ && std::fabs(c.yawOfs) > kYawSoft && c.yawOfs * c.yawRate > 0.0f)
        c.yawRate *= std::exp(-kYawDampEnd * dt);
    c.lateral += c.latVel * dt;
    c.yawOfs += c.yawRate * dt;
    if (std::fabs(c.yawOfs) > 1.6f)
    {
        c.yawOfs = std::max(-1.6f, std::min(1.6f, c.yawOfs));
        c.yawRate = 0.0f;
    }
    const float scrub = std::min(std::fabs(c.v), kScrub * std::fabs(std::sin(c.yawOfs)) * dt);
    c.v -= c.v > 0.0f ? scrub : -scrub;
}

std::string ScreamerScene::ContactSummary(const uint32_t (&n)[4])
{
    char text[200];
    std::snprintf(text, sizeof(text),
                  "contacts: %u car-car impacts, %u car-wall impacts, %u car-car and %u car-wall scrapes", n[0], n[1],
                  n[2], n[3]);
    return text;
}

// Collision footprint of every car model (body and wheels, model coordinates) and the track's
// collision world with the room to the walls along every racing line.
void ScreamerScene::BuildCollision()
{
    bodyBounds_.clear();
    for (CarModel& m : models_)
    {
        m.collisionPoints.clear();
        float x0 = 1e9f, x1 = -1e9f, z0 = 1e9f, z1 = -1e9f, y1 = 0.0f;
        auto bound = [&](float x, float y, float z) {
            x0 = std::min(x0, x), x1 = std::max(x1, x);
            z0 = std::min(z0, z), z1 = std::max(z1, z);
            y1 = std::max(y1, y);
        };
        // Wheels first: they bound the body (on night tracks the bodies carry headlight beams
        // reaching 15 m ahead, which are not part of the car).
        float wx = 0.0f, zf = 0.0f, zr = 0.0f;
        for (const Wheel& w : m.wheels)
        {
            float tx0 = 1e9f, tx1 = -1e9f;
            for (uint32_t i = w.mesh.indexStart; i < w.mesh.indexStart + w.mesh.indexCount && i < indices_.size(); ++i)
            {
                const XMFLOAT3& p = vertices_[indices_[i]].pos;
                bound(p.x + w.offset.x, p.y + w.offset.y, p.z + w.offset.z);
                tx0 = std::min(tx0, p.x + w.offset.x), tx1 = std::max(tx1, p.x + w.offset.x);
            }
            // Tyre centre line: original tyres (kind 2), or the whole wheels of content packs.
            if ((!w.spins || w.smoke) && tx1 > tx0) wx = std::max(wx, std::fabs(0.5f * (tx0 + tx1)));
            if (w.front) zf = std::min(zf, w.offset.z);
            else zr = std::max(zr, w.offset.z);
        }
        constexpr float kOverhang = 2.0f; // body parts reach at most this far beyond the wheels (m)
        const bool wheels = x1 > x0;
        const float ax0 = x0 - kOverhang, ax1 = x1 + kOverhang, az0 = z0 - kOverhang, az1 = z1 + kOverhang;
        // A visual wheelhouse repair must leave the footprint, mass, inertia
        // and tilted contact bounds unchanged. Legacy models use the drawn shell.
        const MeshRange shell = m.contactShell.indexCount ? m.contactShell : m.Shell();
        const uint32_t end = std::min<uint32_t>(shell.indexStart + shell.indexCount, uint32_t(indices_.size()));
        for (uint32_t t = shell.indexStart; t + 2 < end; t += 3)
        {
            // Exterior mirror accessories are not the rigid chassis: including them
            // here would also inflate the footprint-derived mass and yaw inertia.
            if ((vertices_[indices_[t]].pattern >> 29) == 6u) continue;
            bool inside = true;
            for (uint32_t i = t; i < t + 3; ++i)
            {
                const XMFLOAT3& p = vertices_[indices_[i]].pos;
                inside = inside && (!wheels || (p.x >= ax0 && p.x <= ax1 && p.z >= az0 && p.z <= az1));
            }
            if (!inside) continue;
            for (uint32_t i = t; i < t + 3; ++i)
            {
                const XMFLOAT3& p = vertices_[indices_[i]].pos;
                bound(p.x, p.y, p.z);
                if (std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z)) m.collisionPoints.push_back(p);
            }
        }
        std::sort(m.collisionPoints.begin(), m.collisionPoints.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) {
            if (a.x != b.x) return a.x < b.x;
            if (a.y != b.y) return a.y < b.y;
            return a.z < b.z;
        });
        m.collisionPoints.erase(std::unique(m.collisionPoints.begin(), m.collisionPoints.end(),
            [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.x == b.x && a.y == b.y && a.z == b.z; }), m.collisionPoints.end());
        if (x1 > x0 && z1 > z0)
        {
            m.boxX = 0.5f * (x0 + x1);
            m.boxZ = 0.5f * (z0 + z1);
            m.halfW = 0.5f * (x1 - x0);
            m.halfL = 0.5f * (z1 - z0);
            m.roof = std::max(0.8f, y1);
        }
        if (wx > 0.3f) m.wheelX = wx;
        if (zf < -0.5f) m.wheelFrontZ = zf;
        if (zr > 0.5f) m.wheelRearZ = zr;
        // Mass from the footprint (the models are about 1.5x real size: ~70 kg per m^2 gives
        // 1100-1500 kg), box inertia about the yaw axis.
        m.mass = 70.0f * (2.0f * m.halfW) * (2.0f * m.halfL);
        m.inertia = m.mass * ((2.0f * m.halfW) * (2.0f * m.halfW) + (2.0f * m.halfL) * (2.0f * m.halfL)) / 12.0f;
    }

    float maxHalfW = 0.0f;
    for (const CarModel& m : models_) maxHalfW = std::max(maxHalfW, m.halfW);
    // Room to the walls up to the roof of the car that races each line (round 1: 1.4 m for all;
    // a taller car's roof met what hangs lower over the road edge on MAP3 at speed).
    std::vector<float> lineHeights(paths_.size(), 1.4f);
    if (!physicsLegacy_)
        for (size_t i = 0; i < paths_.size(); ++i) lineHeights[i] = std::max(1.4f, models_[i % models_.size()].roof + 0.05f);
    BuildTrackCollision(vertices_, indices_, track_, atlas_, atlasW_, atlasH_, maxHalfW, lineHeights, !physicsLegacy_,
                        paths_, world_, surfaces_);
    for (size_t k = 0; k < models_.size(); ++k)
        LogInfo("Car model %zu footprint: %.2f x %.2f m, roof %.2f m, %.0f kg", k, 2.0f * models_[k].halfW,
                2.0f * models_[k].halfL, models_[k].roof, models_[k].mass);
    BuildSuspension(); // tyre shapes per corner (ScreamerSuspension.cpp)
}

// The track's collision world and the room to the walls along every racing line (folds of the
// lines smoothed first). Touches only its arguments: a course can build the world of each leg it
// loads on its loader thread.
void ScreamerScene::BuildTrackCollision(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                        const MeshRange& track, const std::vector<uint8_t>& atlas, UINT atlasW,
                                        UINT atlasH, float carHalfWidth, const std::vector<float>& lineHeights,
                                        bool cleanLines, std::vector<Path>& paths, CollisionWorld& world,
                                        const SurfaceData& surfaces)
{
    if (cleanLines) CleanRacingLines(paths);
    CollisionWorld::BuildInput in;
    in.vertices = &vertices;
    in.indices = &indices;
    in.range = track;
    in.surfaceData = &surfaces;
    in.atlas = &atlas;
    in.atlasW = atlasW;
    in.atlasH = atlasH;
    for (const Path& p : paths)
    {
        in.keepNear.insert(in.keepNear.end(), p.points.begin(), p.points.end());
        in.lines.push_back(&p.points);
    }
    // S2 verges continue beyond the narrow driving corridor. Include the
    // outer banks and their barriers in the collision grid on wide bends.
    in.radius = surfaces.game == 2 ? 60.0f : 30.0f;
    world.Build(in);

    // Room to the walls along every line: the walls in consecutive slabs across the (banked)
    // road, kRoomStep long, at the height of the car bodies.
    LARGE_INTEGER t0, t1, freq;
    QueryPerformanceCounter(&t0);
    size_t tight = 0, samples = 0;
    for (Path& p : paths)
    {
        const size_t line = size_t(&p - paths.data());
        const float height = line < lineHeights.size() ? lineHeights[line] : 1.4f; // body band top over the road
        tight += MeasureRoom(world, p, height, carHalfWidth + kWallMargin);
        samples += p.roomLeft.size();
    }
    QueryPerformanceCounter(&t1);
    QueryPerformanceFrequency(&freq);
    const CollisionWorld::Stats& st = world.GetStats();
    LogInfo("Collision world: %zu surface faces, %zu wall faces (skipped: %zu see-through, %zu skirts, %zu driven "
            "through: %zu crossed by the racing lines, %zu materials); %zu cells, %.0f ms; wall room along the lines "
            "%.0f ms, %zu of %zu samples closer than a car's half width",
            st.surfaceFaces, st.wallFaces, st.alphaOpenFaces, st.skirtFaces, st.passableFaces, st.crossedFaces,
            st.passableMaterials, st.cells, st.buildMs,
            double(t1.QuadPart - t0.QuadPart) * 1000.0 / double(freq.QuadPart), tight, samples);
}

// Folds where two spline pieces of a racing line overlap (MAP5, lines 7-9 near their start: the
// line turns sharply back for a point, a car on it jumps back and forth): the
// points around a kink sharper than any curve (12 deg between 1 m segments) are replaced by the
// straight run between their neighbours 6 points away.
void ScreamerScene::CleanRacingLines(std::vector<Path>& paths)
{
    constexpr int kWindow = 6;
    const float cosKink = std::cos(12.0f * XM_PI / 180.0f);
    size_t fixedLines = 0, fixedPoints = 0;
    for (Path& p : paths)
    {
        const size_t n = p.points.size();
        if (n < 4 * kWindow) continue;
        std::vector<uint8_t> bad(n, 0);
        size_t kinks = 0;
        for (size_t i = 0; i < n; ++i)
        {
            const XMFLOAT3& a = p.points[(i + n - 1) % n];
            const XMFLOAT3& b = p.points[i];
            const XMFLOAT3& c = p.points[(i + 1) % n];
            const float ux = b.x - a.x, uz = b.z - a.z, vx = c.x - b.x, vz = c.z - b.z;
            const float lu = std::sqrt(ux * ux + uz * uz), lv = std::sqrt(vx * vx + vz * vz);
            if (lu < 1e-3f || lv < 1e-3f || (ux * vx + uz * vz) < cosKink * lu * lv) bad[i] = 1, ++kinks;
        }
        if (!kinks) continue;
        const std::vector<XMFLOAT3> src = p.points;
        const std::vector<float> bank = p.bank;
        for (size_t i = 0; i < n; ++i)
        {
            if (!bad[i]) continue;
            const size_t lo = (i + n - kWindow) % n, hi = (i + kWindow) % n;
            for (int j = 1; j < 2 * kWindow; ++j)
            {
                const size_t q = (lo + size_t(j)) % n;
                const float t = float(j) / float(2 * kWindow);
                XMStoreFloat3(&p.points[q], XMVectorLerp(XMLoadFloat3(&src[lo]), XMLoadFloat3(&src[hi]), t));
                if (!bank.empty()) p.bank[q] = bank[lo] + (bank[hi] - bank[lo]) * t;
                ++fixedPoints;
            }
        }
        for (size_t k = 1; k <= n; ++k)
            p.dist[k] = p.dist[k - 1] +
                        XMVectorGetX(XMVector3Length(XMLoadFloat3(&p.points[k % n]) - XMLoadFloat3(&p.points[k - 1])));
        p.length = p.dist.back();
        ++fixedLines;
    }
    if (fixedLines) LogInfo("Racing lines: %zu with folds smoothed (%zu points moved)", fixedLines, fixedPoints);
}

// The driver moves across the road as in round 1 (first-order approach to the offset the racing
// manners ask for: 0.3 s in traffic or near walls, 1.5 s back to the line), and the heading turns
// with that motion (PlaceCar): no sideways crabbing. The heading follows the speed across the
// road smoothed over 0.2 s (that speed steps when the offset asked for does), at most 20 deg.
void ScreamerScene::SteerToLateral(size_t k, const Manners& manners, float dt)
{
    CarState& c = cars_[k];
    if (latSteer_.size() != cars_.size()) latSteer_.assign(cars_.size(), 0.0f);
    const float before = c.lateral;
    float approach = 1.0f - std::exp(-dt / (manners.crowded ? 0.3f : 1.5f));
    // Crash test: the driver taking over a launched car eases in over 1 s. At once, the offset the
    // traffic around the wreck asks for was a 9-10 m/s sideways step in one frame (and a 13 deg
    // heading flick) for both cars of the T-bone. Other cars (scriptUntil 0) are not affected.
    if (!physicsLegacy_ && c.scriptUntil > 0.0f)
        approach *= std::min(1.0f, std::max(0.0f, static_cast<float>(simTime_ - c.scriptUntil)));
    // A car the course has stopped (finished or out of time: speed cap 0) and standing keeps its
    // place across the road: sliding sideways to the offset the manners ask for at 0 km/h, it
    // walked into the car stopped beside it, the contact pushed it back, and the pair logged an
    // impact at ~20 m/s closing every few seconds until the end (round 4, seed 6: 97 car-car
    // impacts, most of them between two cars standing after the finish). Tracks never set the cap.
    if (!physicsLegacy_ && c.cap <= 0.0f && c.v < 0.5f) approach = 0.0f;
    c.lateral += (manners.lateral - c.lateral) * approach;
    if (physicsLegacy_) return; // the heading untouched
    const float rate = (c.lateral - before) / std::max(dt, 1e-6f);
    latSteer_[k] += (rate - latSteer_[k]) * (1.0f - std::exp(-dt / 0.2f));
}

// The racing manners as the driver acts on them: decisions that flip from one step to the next
// (a car at the edge of the anticipation window) must not shake the car (round 1: the offset
// asked for alternated between the line and the way round a car, a sideways shake at 60 Hz).
// Crowded (quick reactions) holds 0.4 s; a speed limit from a car ahead applies at once and is
// released at 12 m/s^2.
ScreamerScene::Manners ScreamerScene::DriverManners(size_t k, const XMFLOAT3* lineFwd, const XMFLOAT3* lineRight,
                                                     float dt)
{
    Manners m = RacingManners(k, lineFwd, lineRight);
    if (physicsLegacy_) return m;
    if (crowdHold_.size() != cars_.size()) crowdHold_.assign(cars_.size(), 0.0f);
    if (followCap_.size() != cars_.size()) followCap_.assign(cars_.size(), 1e9f);
    // A car flickering in and out of the anticipation window: while crowded holds, the driver
    // keeps the offset it has instead of heading back to the line for one step (kept 0.2 m further
    // from the walls than the room asks for: a held offset is not re-checked against the traffic
    // that made it).
    if (!m.crowded && crowdHold_[k] > 0.0f && std::fabs(m.lateral) < 1e-3f && m.roomLo + 0.4f <= m.roomHi)
        m.lateral = std::max(m.roomLo + 0.2f, std::min(m.roomHi - 0.2f, cars_[k].lateral));
    // Outside the room the walls leave (it narrows while the car is off its line, or the car was
    // pushed): back inside with the quick reactions, not at the 1.5 s pace back to the line.
    const float lat = cars_[k].lateral;
    const bool outside = m.roomLo <= m.roomHi && (lat < m.roomLo + 0.1f || lat > m.roomHi - 0.1f);
    crowdHold_[k] = (m.crowded || outside) ? 0.4f : std::max(0.0f, crowdHold_[k] - dt);
    m.crowded = crowdHold_[k] > 0.0f;
    float& cap = followCap_[k];
    cap = m.vMax <= cap ? m.vMax : std::min(m.vMax, cap + 12.0f * dt);
    if (cap > 150.0f) cap = 1e9f;
    m.vMax = cap;
    return m;
}

void ScreamerScene::BuildLegCollision(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                      const std::vector<uint8_t>& atlas, UINT atlasH,
                                      const std::vector<std::vector<XMFLOAT3>>& lines, CollisionWorld& world)
{
    CollisionWorld::BuildInput in;
    in.vertices = &vertices;
    in.indices = &indices;
    in.range.indexStart = 0;
    in.range.indexCount = static_cast<uint32_t>(indices.size());
    in.atlas = &atlas;
    in.atlasW = 256;
    in.atlasH = atlasH;
    for (const std::vector<XMFLOAT3>& l : lines)
    {
        in.keepNear.insert(in.keepNear.end(), l.begin(), l.end());
        in.lines.push_back(&l);
    }
    in.radius = 30.0f;
    in.openLines = true; // a leg's lines end at its seams
    world.Build(in);
}

std::unique_ptr<ScreamerScene::CollisionJob> ScreamerScene::MakeCollisionJob(std::vector<CollisionPart> parts) const
{
    auto job = std::make_unique<CollisionJob>();
    job->parts = std::move(parts);
    job->lines = paths_;
    for (Path& p : job->lines) p.roomLeft.clear(), p.roomRight.clear();
    for (size_t k = 0; k < paths_.size(); ++k)
        job->heights.push_back(physicsLegacy_ ? 1.4f : std::max(1.4f, models_[k % models_.size()].roof + 0.05f));
    job->versions = pathVersions_;
    job->versions.resize(paths_.size(), 0);
    return job;
}

void ScreamerScene::RunCollisionJob(CollisionJob& job)
{
    LARGE_INTEGER t0, t1, t2, freq;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&t0);
    std::vector<std::pair<const CollisionWorld*, XMFLOAT4X4>> parts;
    for (const CollisionPart& p : job.parts) parts.push_back({p.first.get(), p.second});
    job.world.Merge(parts);
    QueryPerformanceCounter(&t1);
    // Every car's line (the course's rolling lines) against the walls of the legs loaded now.
    job.walled = job.samples = 0;
    for (size_t k = 0; k < job.lines.size(); ++k)
    {
        Path& p = job.lines[k];
        MeasureRoom(job.world, p, job.heights[k], 0.0f);
        for (size_t i = 0; i < p.roomLeft.size(); ++i)
            job.walled += (p.roomLeft[i] < kRoomMax || p.roomRight[i] < kRoomMax) ? 1 : 0;
        job.samples += p.roomLeft.size();
    }
    QueryPerformanceCounter(&t2);
    job.mergeMs = double(t1.QuadPart - t0.QuadPart) * 1000.0 / double(freq.QuadPart);
    job.roomMs = double(t2.QuadPart - t1.QuadPart) * 1000.0 / double(freq.QuadPart);
}

size_t ScreamerScene::InstallCollisionJob(CollisionJob& job)
{
    world_ = std::move(job.world);
    size_t again = 0;
    for (size_t k = 0; k < paths_.size(); ++k)
    {
        const uint64_t now = k < pathVersions_.size() ? pathVersions_[k] : 0;
        if (k < job.lines.size() && k < job.versions.size() && job.versions[k] == now)
        {
            paths_[k].roomLeft = std::move(job.lines[k].roomLeft);
            paths_[k].roomRight = std::move(job.lines[k].roomRight);
            continue;
        }
        // Rebuilt since the job was made (a car crossed a seam): measured here, as SetCarLine does.
        MeasureRoom(world_, paths_[k], physicsLegacy_ ? 1.4f : std::max(1.4f, models_[k % models_.size()].roof + 0.05f), 0.0f);
        ++again;
    }
    LogInfo("Collision world of the course: wall room along the cars' lines: %zu of %zu samples with a wall within "
            "%.0f m", job.walled, job.samples, kRoomMax);
    return again;
}

void ScreamerScene::SetCarsInWorld(const std::vector<uint8_t>& inWorld)
{
    // A car changing from the world's road to its line's plane (or back) is placed on another
    // surface at the next step: its suspension takes that as a move, not as a bump.
    roadChanged_.resize(cars_.size(), 0);
    for (size_t k = 0; k < cars_.size(); ++k)
        if (CarInWorld(k) != (k >= inWorld.size() || inWorld[k] != 0)) roadChanged_[k] = 1;
    inWorld_ = inWorld;
}

// Room to the walls along one racing line: the walls of `world` in consecutive slabs across the
// (banked) road, kRoomStep long, up to `height` over the road (the roof of the car that races the
// line). Returns the samples closer than tight. Static: also for a course leg's own world.
size_t ScreamerScene::MeasureRoom(const CollisionWorld& world, Path& p, float height, float tight)
{
    const size_t n = static_cast<size_t>(std::ceil(p.length / kRoomStep));
    p.roomLeft.assign(n, kRoomMax);
    p.roomRight.assign(n, kRoomMax);
    size_t close = 0;
    for (size_t i = 0; i < n; ++i)
    {
        const PathFrame f = SamplePath(p, (float(i) + 0.5f) * kRoomStep);
        const float tl = std::max(1e-6f, std::sqrt(f.fwd.x * f.fwd.x + f.fwd.z * f.fwd.z));
        const float cb = std::cos(f.bank), sb = std::sin(f.bank);
        CollisionWorld::Box slab;
        slab.base = f.pos;
        slab.fwd = XMFLOAT3(f.fwd.x / tl, 0.0f, f.fwd.z / tl);
        slab.right = XMFLOAT3(slab.fwd.z * cb, -sb, -slab.fwd.x * cb);
        XMStoreFloat3(&slab.up, XMVector3Cross(XMLoadFloat3(&slab.fwd), XMLoadFloat3(&slab.right)));
        slab.halfL = 0.5f * kRoomStep + 0.05f;
        slab.clearance = 0.25f;
        slab.height = height;
        world.SideRoom(slab, kRoomMax, p.roomLeft[i], p.roomRight[i]);
        if (std::min(p.roomLeft[i], p.roomRight[i]) < tight) ++close;
    }
    return close;
}

void ScreamerScene::LateralRoom(const Path& p, float s, float ahead, float halfW, float& lo, float& hi) const
{
    const size_t n = p.roomLeft.size();
    if (n == 0)
    {
        lo = -kRoomMax;
        hi = kRoomMax;
        return;
    }
    float left = kRoomMax, right = kRoomMax;
    for (float d = -4.0f; d <= ahead; d += kRoomStep)
    {
        float u = std::fmod(s + d, p.length);
        if (u < 0.0f) u += p.length;
        const size_t i = std::min(n - 1, static_cast<size_t>(u / kRoomStep));
        left = std::min(left, p.roomLeft[i]);
        right = std::min(right, p.roomRight[i]);
    }
    lo = -(left - halfW - kWallMargin);
    hi = right - halfW - kWallMargin;
}

// AI racing manners with the real footprints. Both cars of a pair follow their own racing
// lines, which converge and cross: their relative motion over the next fraction of a second
// says whether they will be level (nose to tail) and how close side by side. A driver edges
// away from a car that will be alongside closer than the two half widths plus a margin, and
// follows a car ahead that it cannot clear within its room (the road between the walls, at most
// kMaxLateral from its line).
ScreamerScene::Manners ScreamerScene::RacingManners(size_t k, const XMFLOAT3* lineFwd, const XMFLOAT3* lineRight) const
{
    constexpr float kMaxLateral = 3.0f; // farthest the AI leaves its line for traffic (m)
    constexpr float kSideMargin = 0.5f; // m between two cars side by side
    // Wet road (feat/lighting-weather's gap factor): drivers judge the others further ahead in
    // time, keep a longer gap to the car they follow and close on it more gently.
    const float wetGap = 1.0f + 0.5f * wetness_;
    const float kAnticipate = 0.8f * wetGap; // s: how far ahead in time a driver judges the others
    const float kNoseMargin = 1.5f * wetGap; // m between a car and the one it follows
    const CarState& c = cars_[k];
    // Avoidance must reserve the same reconstructed footprint that contacts resolve,
    // rather than planning a pass with the smaller neutral model dimensions.
    auto dimensions = [&](size_t car) {
        const CarModel& model = models_[car % models_.size()];
        if (!physicsLegacy_ && model.reconstructed)
        {
            const CollisionWorld::Box box = CarBox(car);
            return XMFLOAT2(box.halfW, box.halfL);
        }
        return XMFLOAT2(model.halfW, model.halfL);
    };
    const XMFLOAT2 footprint = dimensions(k);
    const XMVECTOR fk = XMLoadFloat3(&lineFwd[k]), rk = XMLoadFloat3(&lineRight[k]);
    Manners out;
    struct Threat
    {
        float dir, clear, width, vFollow;
    } ahead[16];
    int threats = 0;
    float stoppedGap = 1e9f, stoppedOffset = 0.0f, stoppedWidth = 0.0f;
    bool parkedPlayer = false;
    float push = 0.0f; // sideways move away from the cars around (m, + = right)
    for (size_t j = 0; j < cars_.size(); ++j)
    {
        if (j == k) continue;
        const CarState& o = cars_[j];
        if (std::fabs(o.pos.y - c.pos.y) > 3.0f) continue; // other level (bridge)
        const XMFLOAT2 other = dimensions(j);
        const XMVECTOR d = XMLoadFloat3(&o.pos) - XMLoadFloat3(&c.pos);
        const float along = XMVectorGetX(XMVector3Dot(d, fk));
        float side = XMVectorGetX(XMVector3Dot(d, rk));
        const float width = footprint.x + other.x + kSideMargin;
        const float length = footprint.y + other.y + kNoseMargin;
        if (std::fabs(along) > length + 80.0f || std::fabs(side) > width + 25.0f) continue;
        const bool stoppedAhead = rivalPace_.At(k) && o.v < 2.0f && along > 0.0f &&
                                  along < length + std::max(3.0f, c.v * 1.5f);
        const bool parked = stoppedAhead && j == rivalPlayer_ && o.v == 0.0f;
        if (parked)
        {
            // Use the same estimate for choosing a side and deciding whether braking is necessary.
            const PathFrame pass = SamplePath(paths_[c.path], c.s + along);
            side = S1ParkedSide(o.pos, pass.pos, pass.fwdFlat, c.lateral, length, side);
        }
        // A stopped car can occupy the racing line for another whole lap.
        // Reserve room beside the nearest such car before following its speed.
        if (stoppedAhead && along < stoppedGap && std::fabs(side) < width + 1.0f)
        {
            parkedPlayer = parked;
            stoppedGap = along;
            stoppedOffset = c.lateral + side;
            // Leave steering room beyond the predicted clearance. At
            // exactly the follow threshold two stopped cars can remain
            // just short of passing while their steering settles.
            stoppedWidth = width + 0.25f;
        }
        // Relative motion in k's line frame: the cars' velocities over the last contact pass
        // (lines, steering for traffic, slides), or along their lines before the first one.
        const XMVECTOR fj = XMLoadFloat3(&lineFwd[j]);
        XMVECTOR vk = XMVectorScale(fk, c.v), vj = XMVectorScale(fj, o.v);
        if (bodies_.size() == cars_.size())
        {
            vk = XMVectorSet(bodies_[k].vel.x, 0.0f, bodies_[k].vel.y, 0.0f);
            vj = XMVectorSet(bodies_[j].vel.x, 0.0f, bodies_[j].vel.y, 0.0f);
        }
        const float alongRate = XMVectorGetX(XMVector3Dot(vj - vk, fk));
        const float sideRate = XMVectorGetX(XMVector3Dot(vj - vk, rk));
        // Window within the horizon (longer when closing fast: time to brake) in which the two
        // are level.
        const float horizon = std::max(kAnticipate, -alongRate / 20.0f + 0.3f);
        float t0 = 0.0f, t1 = horizon;
        if (std::fabs(alongRate) > 1e-3f)
        {
            float ta = (-length - along) / alongRate, tb = (length - along) / alongRate;
            if (ta > tb) std::swap(ta, tb);
            t0 = std::max(t0, ta);
            t1 = std::min(t1, tb);
        }
        else if (std::fabs(along) >= length)
        {
            continue;
        }
        if (t0 > t1) continue;
        // Least clearance while level, on the side the other car is now (a car right ahead or
        // behind: taken on the other side than the one this car is on or moving to, so that it
        // keeps to its side; deciding from the sign of the offset alone made cars near their
        // line swap sides every step, a +-4 cm shake at 60 Hz).
        const float lean = c.lateral + 0.4f * (k < latSteer_.size() ? latSteer_[k] : 0.0f);
        const float dir = std::fabs(side) > 0.3f ? (side > 0.0f ? 1.0f : -1.0f)
                          : physicsLegacy_      ? (c.lateral >= 0.0f ? 1.0f : -1.0f)
                                                : (lean >= 0.0f ? -1.0f : 1.0f);
        const float clear = std::min(dir * (side + sideRate * t0), dir * (side + sideRate * t1));
        if (clear >= width) continue;
        out.crowded = true;
        push -= dir * (width - clear);
        // The one behind yields: judged from both cars' lines, so that exactly one of two level
        // cars does (j is ahead of k by along in k's frame and by -alongJ in j's).
        const float alongJ = -XMVectorGetX(XMVector3Dot(d, fj));
        if (along - alongJ > 0.0f && threats < 16)
        {
            const float vAhead = XMVectorGetX(XMVector3Dot(vj, fk));
            ahead[threats++] = {dir, clear, width,
                                std::max(0.0f, vAhead + std::max(-6.0f, 1.2f / wetGap * (along - length)))};
        }
    }

    // Room to the walls for the footprint as turned now (slip, contact yaw): its corners reach
    // farther sideways than its half width.
    const float yaw =
        c.slip + c.yawOfs + (k < latSteer_.size() ? SteerYaw(c.v, latSteer_[k]) : 0.0f);
    const float reach = footprint.x * std::fabs(std::cos(yaw)) + footprint.y * std::fabs(std::sin(yaw));
    float roomLo, roomHi;
    const float roomAhead = 6.0f + 0.8f * std::max(c.v, 0.0f);
    LateralRoom(paths_[c.path], c.s, roomAhead, reach, roomLo, roomHi); // ~1 s ahead
    const float lo = std::max(-kMaxLateral, roomLo), hi = std::min(kMaxLateral, roomHi);
    float desired = out.crowded ? c.lateral + push : 0.0f;
    if (roomLo > roomHi) desired = 0.5f * (roomLo + roomHi); // narrower than the car: the middle
    else if (lo <= hi)
    {
        // Pushed beyond kMaxLateral by a contact: no steering back towards the other car.
        const float l = push < 0.0f ? std::min(lo, std::max(c.lateral, roomLo)) : lo;
        const float h = push > 0.0f ? std::max(hi, std::min(c.lateral, roomHi)) : hi;
        desired = std::max(l, std::min(h, desired));
    }
    else desired = std::max(roomLo, std::min(roomHi, desired));
    if (stoppedWidth > 0.0f && roomLo <= roomHi)
    {
        // Once boxed in, the usual line-offset limit can pin a car forever
        // even on an empty straight. Use only the space between the walls.
        const float left = stoppedOffset - stoppedWidth, right = stoppedOffset + stoppedWidth;
        bool preferLeft = c.lateral <= stoppedOffset;
        if (parkedPlayer)
        {
            // Look through the pass with the car straightened. Using its current steering
            // angle here can make a clear lane seem blocked halfway through the manoeuvre.
            float exitLo, exitHi;
            LateralRoom(paths_[c.path], c.s + stoppedGap, roomAhead, footprint.x, exitLo, exitHi);
            preferLeft = S1PreferPassingLeft(left, right, exitLo, exitHi, preferLeft);
        }
        if (left >= roomLo && (right > roomHi || preferLeft))
            desired = std::clamp(std::min(desired, left), roomLo, roomHi);
        else if (right <= roomHi)
            desired = std::clamp(std::max(desired, right), roomLo, roomHi);
    }
    out.lateral = desired;
    out.roomLo = roomLo;
    out.roomHi = roomHi;
    out.crowded = out.crowded || std::fabs(desired) > 0.05f; // the walls take the car off its line
    // Cars ahead still in the way at the reachable offset: follow them.
    const float shift = desired - c.lateral;
    for (int i = 0; i < threats; ++i)
        if (ahead[i].clear - ahead[i].dir * shift < ahead[i].width) out.vMax = std::min(out.vMax, ahead[i].vFollow);
    return out;
}

void ScreamerScene::PlaceCar(size_t k)
{
    CarState& c = cars_[k];
    const CarModel& m = models_[k % models_.size()];
    const PathFrame f = SamplePath(paths_[c.path], c.s);
    const float tl = std::sqrt(f.fwd.x * f.fwd.x + f.fwd.z * f.fwd.z);
    const float tx = tl > 1e-6f ? f.fwd.x / tl : 0.0f, tz = tl > 1e-6f ? f.fwd.z / tl : 1.0f;
    const float slope = tl > 1e-6f ? f.fwd.y / tl : 0.0f; // rise per metre along the line
    const float rx = tz, rz = -tx;                          // right = up x forward
    const float cb = std::cos(f.bank), sb = std::sin(f.bank);
    // On the banked road plane, shifted by the lateral offset.
    const float ox = f.pos.x + rx * c.lateral * cb, oz = f.pos.z + rz * c.lateral * cb;
    // Heading: the line turned by the slip angle, the contact yaw and the driver's moves across
    // the road (+ = right).
    const float steerYaw = k < latSteer_.size() ? SteerYaw(c.v, latSteer_[k]) : 0.0f;
    const float yaw = c.slip + c.yawOfs + steerYaw;
    const float cy = std::cos(yaw), sy = std::sin(yaw);
    const float hx = tx * cy + tz * sy, hz = -tx * sy + tz * cy;
    const float gx = hz, gz = -hx;

    // Road surface under the four wheels (the face nearest to the car's road plane of the last
    // placement, or to the line's plane: banked curves without bank data put the road metres
    // away from the line's plane at the edge of the room), a plane through them gives the
    // height and the tilt.
    const float pdx = ox - c.pos.x, pdz = oz - c.pos.z;
    const bool predicted =
        !physicsLegacy_ && k < placed_.size() && placed_[k] && c.up.y > 0.3f && pdx * pdx + pdz * pdz < 25.0f;
    auto linePlane = [&](float x, float z) {
        const float dx = x - f.pos.x, dz = z - f.pos.z;
        const float across = (dx * rx + dz * rz) / std::max(cb, 0.5f);
        return f.pos.y - across * sb + (dx * tx + dz * tz) * slope;
    };
    auto lineHeight = [&](float x, float z) {
        if (predicted) return c.pos.y - (c.up.x * (x - c.pos.x) + c.up.z * (z - c.pos.z)) / c.up.y;
        return linePlane(x, z);
    };
    const float sgn = carFacing_ < 0.0f ? -1.0f : 1.0f; // model -> chassis axes
    const float wx = std::max(0.5f, m.wheelX), zf = sgn * m.wheelFrontZ, zr = sgn * m.wheelRearZ;
    const float lx[4] = {wx, -wx, wx, -wx}, lz[4] = {zf, zf, zr, zr};
    float h[4], px[4], pz[4];
    bool hit[4];
    int found = 0;
    for (int i = 0; i < 4; ++i)
    {
        px[i] = ox + gx * lx[i] + hx * lz[i], pz[i] = oz + gz * lx[i] + hz * lz[i];
        const float ref = lineHeight(px[i], pz[i]);
        hit[i] = CarInWorld(k) && world_.SurfaceHeight(px[i], pz[i], ref, h[i]);
        // The layer the car's line climbs onto (round 4): where a road runs on under a ramp, the face
        // nearest to the last plane is the road underneath while the line rises with the ramp (seen
        // on a ramp of MAP5: the left wheels stayed on the old road under the ramp, the right ones
        // and the tyres, which stand on the top layer under them, climbed it: the body was pulled
        // off its chassis for several frames). When the line's plane lies more than kLayerGap above
        // the face taken and a higher face lies within kLayerGap of the line's plane, the wheel takes
        // that face: the top layer, bounded by the line's height. Upwards only: a wheel on a kerb or
        // a pavement over the road (the line at road height) and a car on its line's layer find no
        // such face.
        if (hit[i] && predicted)
        {
            constexpr float kLayerGap = 0.1f; // m
            const float lp = linePlane(px[i], pz[i]);
            float hl = 0.0f;
            if (lp - h[i] > kLayerGap && world_.SurfaceHeight(px[i], pz[i], lp, hl) && hl > h[i] + kLayerGap &&
                std::fabs(hl - lp) < kLayerGap)
            {
                h[i] = hl;
                ++lineLayerPlacements_;
            }
        }
        if (hit[i]) ++found;
        else h[i] = ref;
    }
    // Wheels with no road under them go from the plane of the last placement towards the racing
    // line's own road plane, raised or lowered to the wheels on the road, by at most kMissPull per
    // metre travelled (a short gap, e.g. between a road and a raised divider, is crossed on the last
    // plane; more than 1 m off: at once). A car outside the collision world (course mode: its leg
    // not merged yet, released, or placed for another route) takes the line's plane at once (the
    // suspension carries the body over that change: SetCarsInWorld). The last plane alone carried
    // the wheels on along its slope with nothing to bring them back: round 3 found chassis up to
    // 220 m off their lines over a leg (once the leg's world arrived, a car 20 m above its line met
    // the walls of a structure over its road at full speed), and a car with two wheels past a fork's
    // road edge (no ground there but the eye's fill) riding 0.25 m above the road.
    if (predicted && !CarInWorld(k))
    {
        for (int i = 0; i < 4; ++i) h[i] = linePlane(px[i], pz[i]);
    }
    else if (predicted && found < 4)
    {
        constexpr float kMissPull = 0.1f; // m per m travelled
        float off = 0.0f;
        for (int i = 0; i < 4; ++i)
            if (hit[i]) off += h[i] - linePlane(px[i], pz[i]);
        if (found > 0) off /= float(found);
        const float step = kMissPull * std::sqrt(pdx * pdx + pdz * pdz);
        for (int i = 0; i < 4; ++i)
        {
            if (hit[i]) continue;
            const float d = linePlane(px[i], pz[i]) + off - h[i]; // h[i]: the last plane here
            h[i] += std::fabs(d) > 1.0f ? d : std::max(-step, std::min(step, d));
        }
    }
    const float across = ((h[0] + h[2]) - (h[1] + h[3])) / (4.0f * wx);      // rise per metre to the right
    const float along = ((h[0] + h[1]) - (h[2] + h[3])) / (2.0f * (zf - zr)); // rise per metre forward
    const float y = 0.25f * (h[0] + h[1] + h[2] + h[3]) - along * 0.5f * (zf + zr);

    XMVECTOR fwd = XMVector3Normalize(XMVectorSet(hx, along, hz, 0.0f));
    XMVECTOR right = XMVectorSet(gx, across, gz, 0.0f);
    const XMVECTOR up = XMVector3Normalize(XMVector3Cross(fwd, right));
    right = XMVector3Normalize(XMVector3Cross(up, fwd));
    fwd = XMVector3Cross(right, up);
    XMStoreFloat3(&c.fwd, fwd);
    XMStoreFloat3(&c.right, right);
    XMStoreFloat3(&c.up, up);
    c.pos = XMFLOAT3(ox, y, oz);
    if (placed_.size() != cars_.size()) placed_.assign(cars_.size(), 0);
    placed_[k] = 1;
}

CollisionWorld::Box ScreamerScene::CarBox(size_t k) const
{
    const CarState& c = cars_[k];
    const CarModel& m = models_[k % models_.size()];
    const float sgn = carFacing_ < 0.0f ? -1.0f : 1.0f;
    CollisionWorld::Box b;
    const float bx = sgn * m.boxX, bz = sgn * m.boxZ;
    b.base = XMFLOAT3(c.pos.x + c.right.x * bx + c.fwd.x * bz, c.pos.y + c.right.y * bx + c.fwd.y * bz,
                      c.pos.z + c.right.z * bx + c.fwd.z * bz);
    b.right = c.right;
    b.up = c.up;
    b.fwd = c.fwd;
    b.halfW = m.halfW;
    b.halfL = m.halfL;
    b.height = m.roof;
    // Legacy shells include decorative geometry that is not a physical closed body.
    // Keep their established footprint until that model is explicitly reconstructed.
    if (!physicsLegacy_ && m.reconstructed && !m.collisionPoints.empty())
    {
        if (bodyBounds_.size() != cars_.size()) bodyBounds_.resize(cars_.size());
        BodyBoundsCache& cached = bodyBounds_[k];
        const XMMATRIX local = BodyLocal(k, true);
        XMFLOAT4X4 pose;
        XMStoreFloat4x4(&pose, local);
        if (!cached.valid || std::memcmp(&cached.pose, &pose, sizeof(pose)) != 0)
        {
            cached.pose = pose;
            cached.halfW = m.halfW;
            cached.halfL = m.halfL;
            cached.roof = m.roof;
            for (const XMFLOAT3& point : m.collisionPoints)
            {
                const XMVECTOR p = XMVector3TransformCoord(XMLoadFloat3(&point), local);
                cached.halfW = std::max(cached.halfW, std::fabs(XMVectorGetX(p) - bx));
                cached.halfL = std::max(cached.halfL, std::fabs(XMVectorGetZ(p) - bz));
                cached.roof = std::max(cached.roof, XMVectorGetY(p));
            }
            cached.valid = true;
        }
        b.halfW = cached.halfW;
        b.halfL = cached.halfL;
        b.height = cached.roof;
    }
    if (m.reconstructed && !suspModels_.empty())
    {
        // Steered tyres can protrude past the neutral shell. Use the same wheel pivots
        // and tread dimensions as rendering/suspension, not a permanently inflated box.
        const SuspensionModel& sm = suspModels_[k % suspModels_.size()];
        for (int i = 0; i < 4; ++i)
        {
            const SuspensionCorner& q = sm.corner[i];
            if (q.tyre < 0) continue;
            const float angle = i < 2 ? c.steer : 0.0f;
            const float cs = std::cos(angle), sn = std::sin(angle);
            constexpr float rimLip = 0.01f;
            const float xlo = q.x + std::min(q.x0 * cs, q.x1 * cs) - q.radius * std::fabs(sn) - rimLip * std::fabs(cs);
            const float xhi = q.x + std::max(q.x0 * cs, q.x1 * cs) + q.radius * std::fabs(sn) + rimLip * std::fabs(cs);
            const float zlo = q.z + std::min(-q.x0 * sn, -q.x1 * sn) - q.radius * std::fabs(cs) - rimLip * std::fabs(sn);
            const float zhi = q.z + std::max(-q.x0 * sn, -q.x1 * sn) + q.radius * std::fabs(cs) + rimLip * std::fabs(sn);
            b.halfW = std::max(b.halfW, std::max(std::fabs(xlo - m.boxX), std::fabs(xhi - m.boxX)));
            b.halfL = std::max(b.halfL, std::max(std::fabs(zlo - m.boxZ), std::fabs(zhi - m.boxZ)));
        }
    }
    return b;
}

// The solver's response for a car driven along its racing line, mapped back onto that state:
// position correction to distance along the line and lateral offset, velocity change to speed
// and sideways slide, yaw kick to the heading deviation the driver then catches. A car driven
// from outside (player, network car) gets push / dVel / dYawRate through onExternalContact: the
// local player's driver applies them to its own pose and velocity, a network car's owner
// resolves its side on its own machine (dropped here).
void ScreamerScene::ApplyContactResponse(size_t k, const CarBody& b)
{
    cars_[k].stepSources.Include(b);
    if (b.push.x == 0.0f && b.push.y == 0.0f && b.dVel.x == 0.0f && b.dVel.y == 0.0f && b.dYawRate == 0.0f) return;
    CarState& c = cars_[k];
    if (c.external)
    {
        const XMFLOAT3 before = c.pos;
        if (onExternalContact)
            onExternalContact(k, XMFLOAT3(b.push.x, 0.0f, b.push.y), XMFLOAT3(b.dVel.x, 0.0f, b.dVel.y), b.dYawRate);
        if (k < externalResponded_.size() &&
            (c.pos.x != before.x || c.pos.y != before.y || c.pos.z != before.z)) externalResponded_[k] = 1;
        return;
    }
    const PathFrame f = SamplePath(paths_[c.path], c.s);
    const float tl = std::max(1e-6f, std::sqrt(f.fwd.x * f.fwd.x + f.fwd.z * f.fwd.z));
    const float tx = f.fwd.x / tl, tz = f.fwd.z / tl, rx = tz, rz = -tx;
    const float cb = std::max(0.5f, std::cos(f.bank));
    const float pushLat = (b.push.x * rx + b.push.y * rz) / cb, dvLat = (b.dVel.x * rx + b.dVel.y * rz) / cb;
    c.s += b.push.x * tx + b.push.y * tz;
    c.lateral += pushLat;
    c.v = std::max(-kMaxRebound, c.v + b.dVel.x * tx + b.dVel.y * tz);
    c.latVel += dvLat;
    c.yawRate += b.dYawRate;
    // The contact stops the driver's move across the road towards what it hit (otherwise the
    // car keeps steering into the other car or the wall); the heading stays where it was and
    // the driver straightens it (contact yaw, SettleContact).
    if (k < latSteer_.size() && (latSteer_[k] * pushLat < 0.0f || latSteer_[k] * dvLat < 0.0f))
    {
        c.yawOfs += SteerYaw(c.v, latSteer_[k]);
        latSteer_[k] = 0.0f;
    }
    PlaceCar(k);
}

void ScreamerScene::NudgeCar(size_t k, const XMFLOAT2& push, float speedFactor, float yawKick)
{
    if (k >= cars_.size() || cars_[k].external) return;
    CarState& c = cars_[k];
    const PathFrame f = SamplePath(paths_[c.path], c.s);
    const float tl = std::max(1e-6f, std::sqrt(f.fwd.x * f.fwd.x + f.fwd.z * f.fwd.z));
    const float tx = f.fwd.x / tl, tz = f.fwd.z / tl, rx = tz, rz = -tx;
    const float cb = std::max(0.5f, std::cos(f.bank));
    c.s += push.x * tx + push.y * tz;
    c.lateral += (push.x * rx + push.y * rz) / cb;
    c.v *= speedFactor;
    c.yawOfs = std::max(-1.6f, std::min(1.6f, c.yawOfs + yawKick));
    PlaceCar(k);
}

// Contact pass of one substep over all cars: their footprints from the chassis frames,
// velocities from the motion since the previous substep, the solver's response applied back.
void ScreamerScene::Collide(float dt)
{
    const size_t n = cars_.size();
    bodies_.resize(n);
    externalResponded_.assign(n, 0);
    for (size_t k = 0; k < n; ++k)
    {
        const CarState& c = cars_[k];
        const CarModel& m = models_[k % models_.size()];
        CarBody& b = bodies_[k];
        b.box = CarBox(k);
        // A car whose driver answers its own contacts (the classic S1 car) is an obstacle: the
        // others give way to it, the walls push it back (position only; not while its driver
        // throws it, the driver keeps the turned car inside the walls then).
        b.obstacle = c.ownContacts;
        b.walls = CarInWorld(k) && !(c.ownContacts && c.thrown);
        b.active = !c.finished;
        b.mass = m.mass;
        b.inertia = m.inertia;
        if (c.external)
        {
            // Moved by its driver once per fixed step (not per substep): its own velocity.
            b.vel = XMFLOAT2(c.extVel.x, c.extVel.z);
            b.yawRate = c.extYawRate;
            continue;
        }
        b.vel = XMFLOAT2((b.box.base.x - c.prevBase.x) / dt, (b.box.base.z - c.prevBase.z) / dt);
        float dyaw = std::atan2(c.fwd.x, c.fwd.z) - c.prevYaw;
        if (dyaw > XM_PI) dyaw -= XM_2PI;
        if (dyaw < -XM_PI) dyaw += XM_2PI;
        b.yawRate = dyaw / dt;
    }
    // Wet road: bodywork and barriers slide more easily (wall friction with the tyre grip,
    // car-car friction a little lower); the dry values otherwise.
    ContactParams params = contactParams_;
    if (wetness_ > 0.0f)
    {
        params.frictionWall *= GripScale();
        params.frictionCar *= 1.0f - 0.1f * wetness_;
    }
    ResolveContacts(world_, bodies_, params, stepContacts_);
    bool corrected = false;
    for (size_t k = 0; k < n; ++k)
    {
        corrected = corrected || bodies_[k].push.x != 0.0f || bodies_[k].push.y != 0.0f;
        ApplyContactResponse(k, bodies_[k]);
    }
    if (corrected) SettleContactPoses();
    for (size_t k = 0; k < n; ++k)
    {
        CarState& c = cars_[k];
        c.prevBase = CarBox(k).base;
        c.prevYaw = std::atan2(c.fwd.x, c.fwd.z);
    }
}

bool ScreamerScene::SettleContactPoses()
{
    const size_t n = cars_.size();
    if (bodies_.size() != n) return false;
    std::vector<CarBody> settled = bodies_;
    std::vector<ContactEvent> ignored;
    bool corrected = false;
    for (int pass = 0; pass < 3; ++pass)
    {
        for (size_t k = 0; k < n; ++k)
        {
            const CollisionWorld::Box actual = CarBox(k);
            if (!cars_[k].external || (k < externalResponded_.size() && externalResponded_[k])) settled[k].box = actual;
            else
            {
                settled[k].box.halfW = actual.halfW;
                settled[k].box.halfL = actual.halfL;
                settled[k].box.height = actual.height;
            }
            settled[k].vel = {0, 0};
            settled[k].yawRate = 0.0f;
        }
        ignored.clear();
        ResolveContacts(world_, settled, contactParams_, ignored);
        bool moved = false;
        for (size_t k = 0; k < n; ++k)
        {
            moved = moved || settled[k].push.x != 0.0f || settled[k].push.y != 0.0f;
            ApplyContactResponse(k, settled[k]);
        }
        corrected = corrected || moved;
        if (!moved) break;
    }
    for (size_t k = 0; k < n; ++k)
    {
        bodies_[k].box = !cars_[k].external || (k < externalResponded_.size() && externalResponded_[k])
                            ? CarBox(k) : settled[k].box;
        cars_[k].prevBase = CarBox(k).base;
        cars_[k].prevYaw = std::atan2(cars_[k].fwd.x, cars_[k].fwd.z);
    }
    return corrected;
}

// One fixed simulation step: the cars driven from outside (player, network: onStep, once per
// step), then the AI drivers and the contacts in substeps of at most kMaxSubstepMove metres of
// travel (no tunnelling through walls or cars at any speed).
void ScreamerScene::Advance(float dt)
{
    if (onStep) onStep(dt); // simTime_ is still the start of the step
    LARGE_INTEGER start, end;
    QueryPerformanceCounter(&start);
    float move = 0.0f;
    for (CarState& c : cars_)
    {
        c.stepSources = {}; // onStep has consumed the preceding fixed step.
        move = std::max(move, (std::fabs(c.v) + std::fabs(c.latVel)) * dt);
    }
    const int sub = std::min(8, std::max(1, static_cast<int>(std::ceil(move / kMaxSubstepMove))));
    const float h = dt / float(sub);
    stepContacts_.clear();
    LARGE_INTEGER t0, t1;
    for (int i = 0; i < sub; ++i)
    {
        if (!onMatchContacts) Step(h);
        simTime_ += h;
        QueryPerformanceCounter(&t0);
        for (size_t k = 0; k < cars_.size(); ++k)
            if (!cars_[k].external) PlaceCar(k); // external cars: pose from their driver
        Collide(h);
        QueryPerformanceCounter(&t1);
        contactTicks_ += t1.QuadPart - t0.QuadPart;
    }
    StepKnockProps(dt); // knock-over props (classic races; none otherwise)
    LARGE_INTEGER s0, s1;
    QueryPerformanceCounter(&s0);
    UpdateSuspension(dt); // wheels on the road, body on its springs (ScreamerSuspension.cpp)
    QueryPerformanceCounter(&s1);
    suspTicks_ += s1.QuadPart - s0.QuadPart;
    if (!physicsLegacy_)
    {
        QueryPerformanceCounter(&t0);
        // Springs can change the drawn footprint after the driving/contact substeps.
        // Keep the resulting body pose, nearby cars and the new tyre support consistent.
        for (int pass = 0; pass < 3; ++pass)
        {
            if (!SettleContactPoses()) break;
            UpdateSuspension(0.0f);
        }
        QueryPerformanceCounter(&t1);
        contactTicks_ += t1.QuadPart - t0.QuadPart;
    }
    ++physicsSteps_;
    physicsSubsteps_ += uint64_t(sub);
    traceSubsteps_ += uint32_t(sub);
    QueryPerformanceCounter(&end);
    physicsTicks_ += end.QuadPart - start.QuadPart;

    // One event per car per contact per step: the substeps of a contact are merged (impulses
    // added, the strongest impact kept).
    const size_t first = contacts_.size();
    for (const ContactEvent& e : stepContacts_)
    {
        ContactEvent* same = nullptr;
        for (size_t i = first; i < contacts_.size() && !same; ++i)
        {
            ContactEvent& m = contacts_[i];
            if (m.carA != e.carA || m.carB != e.carB) continue;
            if (e.carB == 0xFFFFFFFFu &&
                m.normal.x * e.normal.x + m.normal.y * e.normal.y + m.normal.z * e.normal.z < 0.8f)
                continue;
            same = &m;
        }
        if (!same)
        {
            contacts_.push_back(e);
            continue;
        }
        same->impulse += e.impulse;
        same->type = std::min(same->type, e.type);
        if (e.relSpeed > same->relSpeed)
        {
            same->relSpeed = e.relSpeed;
            same->position = e.position;
            same->normal = e.normal;
        }
    }

    if (onMatchContacts) onMatchContacts(dt, first);

    // Statistics (car-car contacts once per pair) and the log: impacts, and scrapes when they
    // start.
    const size_t n = cars_.size();
    lastTouch_.resize(n * (n + 1), -1e9);
    for (size_t i = first; i < contacts_.size(); ++i)
    {
        const ContactEvent& e = contacts_[i];
        const bool wall = e.carB == 0xFFFFFFFFu;
        if (!wall && e.carA > e.carB) continue;
        const size_t key = size_t(e.carA) * (n + 1) + (wall ? n : size_t(e.carB));
        const bool started = simTime_ - lastTouch_[key] > 0.3; // a scrape after 0.3 s without contact
        lastTouch_[key] = simTime_;
        const int kind = e.type == 2 ? (wall ? 3 : 2) : (wall ? 1 : 0);
        ++lapContacts_[kind];
        ++totalContacts_[kind];
        if (logContacts_ && (e.type != 2 || started))
        {
            static const char* const kWhat[4] = {"hits car", "hits a wall", "scrapes car", "scrapes a wall"};
            const CarState& c = cars_[e.carA];
            LogInfo("Contact at %.2f s: car %u (%.0f km/h, path %zu, s %.0f m, lateral %.1f m) %s%s at (%.1f, %.1f, "
                    "%.1f) normal (%.2f, %.2f), closing %.1f m/s, dv %.2f m/s",
                    simTime_, e.carA, c.v * kKmhPerMs, c.path, c.s, c.lateral, kWhat[kind],
                    wall ? "" : (" " + std::to_string(e.carB)).c_str(), e.position.x, e.position.y, e.position.z,
                    e.normal.x, e.normal.z, e.relSpeed, e.impulse);
        }
    }
}

// Start of a race (or of the crash test): racing lines, the chassis on the road, contact state.
// Checks the grid: no footprint overlaps another one or a wall.
void ScreamerScene::ResetCollisions()
{
    for (size_t k = 0; k < cars_.size(); ++k) cars_[k].path = k;
    for (uint32_t& n : lapContacts_) n = 0;
    for (uint32_t& n : totalContacts_) n = 0;
    lastTouch_.clear();
    bodies_.clear();
    placed_.assign(cars_.size(), 0);
    latSteer_.assign(cars_.size(), 0.0f);
    crowdHold_.assign(cars_.size(), 0.0f);
    followCap_.assign(cars_.size(), 1e9f);
    susp_.assign(cars_.size(), SuspensionState{});
    if (crashTest_) SetupCrashTest();
    if (scorchTest_) SetupScorchTest(); // jet scorch test (ScreamerScorch.cpp)
    if (envTest_) SetupEnvDamageTest(); // --env-damage-test (ScreamerEnvDamage.cpp)
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        if (!cars_[k].external) PlaceCar(k); // a player / network car is on the grid already (onReset)
        CarState& c = cars_[k];
        c.prevBase = CarBox(k).base;
        c.prevYaw = std::atan2(c.fwd.x, c.fwd.z);
    }
    UpdateSuspension(0.0f); // wheels and bodies at rest on the road

    float gap = 1e9f;
    size_t ga = 0, gb = 0, walls = 0;
    std::vector<uint32_t> candidates;
    for (size_t i = 0; i < cars_.size(); ++i)
    {
        const CollisionWorld::Box bi = CarBox(i);
        for (size_t j = i + 1; j < cars_.size(); ++j)
        {
            const float g = FootprintGap(bi, CarBox(j));
            if (g < gap) gap = g, ga = i, gb = j;
        }
        CollisionWorld::WallContact wc;
        world_.GatherWalls(bi, 0.5f, candidates);
        if (world_.DeepestWallContact(bi, candidates, wc)) ++walls;
    }
    LogInfo("Start: %zu cars, smallest gap between two footprints %.2f m (cars %zu and %zu)%s, %zu touching a wall",
            cars_.size(), gap, ga, gb, gap < 0.0f ? " - OVERLAP" : "", walls);
}

// --crash-test: scripted collisions on the start straight. Launched cars coast without a
// driver until scriptUntil, then the AI drivers take over and return to their lines.
void ScreamerScene::SetupCrashTest()
{
    if (cars_.size() < 7) return;
    auto set = [&](size_t k, size_t path, float s, float lateral, float v, float latVel, float yaw, float until) {
        CarState& c = cars_[k];
        c.path = std::min(path, paths_.size() - 1);
        c.s = s;
        c.lateral = lateral;
        c.v = v;
        c.latVel = latVel;
        c.yawOfs = yaw;
        c.scriptUntil = until;
    };
    // On the start straight; even racing lines start in the left column of the grid, odd ones
    // in the right column. Rear-end with an offset (left column): car 0 at 38 m/s into car 1,
    // parked 45 m ahead, 0.9 m to the right.
    set(0, 0, 0.0f, 0.0f, 38.0f, 0.0f, 0.0f, 4.0f);
    set(1, 0, 45.0f, 0.9f, 0.0f, 0.0f, 0.0f, 4.0f);
    // T-bone (right column): car 3 at 40 m/s into car 4, parked across its line 60 m ahead.
    set(3, 3, 0.0f, 0.0f, 40.0f, 0.0f, 0.0f, 4.0f);
    set(4, 3, 60.0f, 0.0f, 0.0f, 0.0f, 1.5708f, 4.0f);
    // Into the left wall, farther on: car 2 at 32 m/s heading 16 deg to the left.
    set(2, 2, 100.0f, 0.0f, 32.0f, -9.0f, -0.28f, 3.0f);
    // Side swipe (right column, farther on): cars 5 and 6 side by side at 30 m/s (0.6 m apart),
    // converging.
    set(5, 5, 130.0f, -2.0f, 30.0f, 4.0f, 0.08f, 2.5f);
    set(6, 5, 130.0f, 2.0f, 30.0f, -2.0f, -0.04f, 2.5f);
    // The others wait on the grid, then race through the wreckage.
    for (size_t k = 7; k < cars_.size(); ++k) set(k, k, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 5.0f);
    LogInfo("Crash test: rear-end (cars 0, 1), wall (car 2), T-bone (cars 3, 4), side swipe (cars 5, 6); "
            "cars 7+ start at 5 s");
}
