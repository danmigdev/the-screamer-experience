// Jet scorch hooks of ScreamerScene (the heat model is CarDamage::Heat, src/DamageHeat.cpp): the
// jets' plumes from the thrusters every update, --scorch-test (the followed car held right behind
// the Bullet at full thrust), headless dumps and statistics.

#include "ScreamerScene.h"

#include <cmath>
#include <cwchar>
#include <fstream>
#include <iterator>
#include <string>

using namespace DirectX;

namespace
{
constexpr float kScorchStart = 60.0f;    // the jet's place on its line in the test (m): ahead of the grid
constexpr float kScorchClearance = 0.4f; // between the two footprints (m): no contact
constexpr float kScorchHold = 7.0f;      // the followed car is held behind the jet this long (s)
// Test checkpoints (s): the held car's state logged, and dumped with --damage-dump.
constexpr double kScorchCheckpoints[] = {0.0, 1.0, 2.0, 3.5, 5.0, 7.0, 9.0};
} // namespace

void ScreamerScene::ConfigureScorch(bool enabled, bool test)
{
    scorchEnabled_ = enabled && damageEnabled_;
    scorchTest_ = scorchEnabled_ && test;
    damage_.SetHeatEnabled(scorchEnabled_);
    // Holds the followed car behind the jet at the start of every fixed step (a player or network
    // race installs its own step hook: the test is for AI races).
    if (scorchTest_ && !onStep) onStep = [this](float) { HoldScorchTest(); };
    LogInfo("Jet scorch %s%s", scorchEnabled_ ? "on" : (damageEnabled_ ? "off (--no-scorch)" : "off (--no-damage)"),
            scorchTest_ ? ", scripted exposure behind the Bullet (--scorch-test)" : "");
}

void ScreamerScene::SetupScorchTest()
{
    scorchJet_ = SIZE_MAX;
    for (size_t k = 0; k < cars_.size() && scorchJet_ == SIZE_MAX; ++k)
    {
        const CarModel& m = models_[k % models_.size()];
        if (m.lampKind == 5 && m.lamps.indexCount > 0) scorchJet_ = k;
    }
    if (scorchJet_ == SIZE_MAX || cars_.size() < 2)
    {
        LogWarn("Scorch test: no car with a jet thruster on this track");
        return;
    }
    scorchFollower_ = followCar_ < cars_.size() && followCar_ != scorchJet_ ? followCar_ : (scorchJet_ + 1) % cars_.size();
    // Footprints along the line (model +Z is the rear when carFacing_ < 0): the jet's rear and the
    // follower's nose, a little clearance between them.
    const float sgn = carFacing_ < 0.0f ? -1.0f : 1.0f;
    const CarModel& jm = models_[scorchJet_ % models_.size()];
    const CarModel& fm = models_[scorchFollower_ % models_.size()];
    const float jetRear = jm.halfL - sgn * jm.boxZ, followerFront = fm.halfL + sgn * fm.boxZ;
    scorchGap_ = jetRear + followerFront + kScorchClearance;
    CarState& j = cars_[scorchJet_];
    j.path = scorchJet_ % paths_.size();
    j.s = kScorchStart;
    j.lateral = 0.0f;
    j.v = 0.0f;
    j.scriptUntil = 0.0f;
    CarState& f = cars_[scorchFollower_];
    f.path = j.path;
    f.s = j.s - scorchGap_;
    f.lateral = 0.0f;
    f.v = 0.0f;
    f.scriptUntil = kScorchHold; // coasts (no driver) while held; driven by the AI afterwards
    scorchCheckpoint_ = 0;
    LogInfo("Scorch test: car %zu (jet) standing at %.0f m on line %zu, car %zu held %.2f m behind it (%.2f m between "
            "the footprints) for %.0f s",
            scorchJet_, kScorchStart, j.path, scorchFollower_, scorchGap_, kScorchClearance, kScorchHold);
}

void ScreamerScene::HoldScorchTest()
{
    if (!scorchTest_ || scorchJet_ >= cars_.size() || scorchFollower_ >= cars_.size() || simTime_ >= kScorchHold) return;
    // Right behind the jet, on its line, at its speed (start of every fixed step).
    const CarState& j = cars_[scorchJet_];
    CarState& f = cars_[scorchFollower_];
    f.path = j.path;
    f.s = j.s - scorchGap_;
    f.lateral = j.lateral;
    f.v = j.v;
    f.slip = j.slip;
    f.latVel = 0.0f;
    f.yawOfs = 0.0f;
    f.yawRate = 0.0f;
}

void ScreamerScene::UpdateScorch(double t)
{
    if (!scorchEnabled_ || !damage_.Ready()) return;
    // The jets of this update: nozzle (the effects' disc fit, once per lamp range) placed with the
    // body as drawn, and the throttle.
    scorchPlumes_.clear();
    for (const ThrusterState& th : thrusters_)
    {
        const JetNozzle* nz = nullptr;
        for (const auto& e : scorchNozzles_)
            if (e.first == th.lamps.indexStart) nz = &e.second;
        if (!nz)
        {
            scorchNozzles_.push_back({th.lamps.indexStart, FindJetNozzle(vertices_, indices_, th.lamps, atlas_, atlasW_, atlasH_)});
            nz = &scorchNozzles_.back().second;
            LogInfo("Jet scorch: car %u nozzle %s at (%.3f, %.3f, %.3f) m, radius %.3f m, axis (%.2f, %.2f, %.2f)", th.car,
                    nz->valid ? "found" : "NOT found", nz->centre.x, nz->centre.y, nz->centre.z, nz->radius, nz->normal.x,
                    nz->normal.y, nz->normal.z);
        }
        if (!nz->valid) continue;
        const XMMATRIX w = XMLoadFloat4x4(&th.world);
        DamagePlume p;
        p.car = th.car;
        XMStoreFloat3(&p.origin, XMVector3TransformCoord(XMLoadFloat3(&nz->centre), w));
        XMStoreFloat3(&p.axis, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&nz->normal), w)));
        p.radius = nz->radius;
        p.throttle = th.throttle;
        scorchPlumes_.push_back(p);
    }
    damage_.Heat(scorchPlumes_, damagePoses_, t);

    // --scorch-test: the held car at the checkpoints (logged; dumped with --damage-dump).
    if (!scorchTest_ || scorchJet_ >= cars_.size()) return;
    while (scorchCheckpoint_ < std::size(kScorchCheckpoints) && t >= kScorchCheckpoints[scorchCheckpoint_] - 1e-9)
    {
        const double at = kScorchCheckpoints[scorchCheckpoint_++];
        const CarState& j = cars_[scorchJet_];
        const XMFLOAT3& a = carPositions_[scorchJet_];
        const XMFLOAT3& b = carPositions_[scorchFollower_];
        const float dist = std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
        std::string state = damage_.DescribeHeat(scorchFollower_);
        if (!state.empty() && state.back() == '\n') state.pop_back();
        LogInfo("Scorch test %.1f s: jet %.0f km/h, throttle %.2f, flame level %.2f; car %zu %.2f m behind (chassis), %s", t,
                j.v * 3.6f, j.throttle, damage_.HeatLevel(static_cast<uint32_t>(scorchJet_)), scorchFollower_, dist,
                state.c_str());
        if (damageDump_.empty()) continue;
        wchar_t name[96];
        swprintf_s(name, L"scorch_car%zu_%zu_t%.1f.ply", scorchFollower_, scorchCheckpoint_, at);
        char label[64];
        snprintf(label, sizeof(label), "scorch_t%.1f", at);
        DumpDamage(name, scorchFollower_, label);
        char head[160];
        snprintf(head, sizeof(head), "\n[%.2f s] scorch test: jet %.0f km/h, flame level %.2f, held car %.2f m behind\n", t,
                 j.v * 3.6f, damage_.HeatLevel(static_cast<uint32_t>(scorchJet_)), dist);
        std::ofstream(damageDump_ + L"\\damage_report.txt", std::ios::binary | std::ios::app) << head << damage_.DescribeHeat(scorchFollower_);
    }
}

std::string ScreamerScene::ScorchSummary() const
{
    if (!damage_.Ready() || !scorchEnabled_) return std::string();
    const CarDamage::HeatCounters& h = damage_.HeatCost();
    char line[640];
    snprintf(line, sizeof(line),
             "Jet scorch: %zu jet(s), %llu ticks of 1/30 s (%llu dropped), %llu car tests, %llu vertex evaluations, %llu "
             "record repacks; cost %.4f ms per frame on average, worst %.3f ms; jet level max %.2f, %.1f s at >= 0.9\n",
             scorchPlumes_.size(), static_cast<unsigned long long>(h.ticks), static_cast<unsigned long long>(h.skippedTicks),
             static_cast<unsigned long long>(h.carTests), static_cast<unsigned long long>(h.vertexEvals),
             static_cast<unsigned long long>(h.repacks), damageFrames_ ? h.ms / double(damageFrames_) : 0.0, h.maxMs,
             h.maxLevel, h.fullThrust);
    std::string out = line;
    for (size_t k = 0; k < damage_.CarCount(); ++k)
    {
        const CarDamage::HeatCarStats s = damage_.HeatStats(k);
        if (s.ticks == 0 && s.maxChar <= 0.0f && s.maxSoot <= 0.0f) continue; // never near a jet
        out += "  " + damage_.DescribeHeat(k);
    }
    return out;
}
