#include "DestructionMatch.h"
#include "DestructionStadium.h"
#include "DestructionDocks.h"
#include "DestructionBowl.h"
#include "DestructionCross.h"
#include "DestructionMerge.h"

#include <cmath>

using namespace DirectX;

DestructionMatch::~DestructionMatch()
{
    if (bracket_) bracket_->Interrupt(ticket_);
}

bool DestructionMatch::CheckRoster(const ScreamerScene& s, size_t drivers)
{
    // Both the grid and the bracket cycle through the reordered model list.
    // A higher part owner can leave an empty slot inside that list.
    if (s.models_.empty()) return false;
    for (size_t i = 0; i < std::min(drivers, s.models_.size()); ++i)
    {
        if (s.models_[i].body.indexCount) continue;
        LogError("Destruction requires a car body for model %zu", s.OriginalModel(i));
        return false;
    }
    return true;
}

bool DestructionMatch::SetDuel(ScreamerScene& s, destruction::Playoffs& bracket)
{
    if (!bracket.Next() || s.CarCount() != 2 || !CheckRoster(s, bracket.Entrants())) return false;
    bracket_ = &bracket;
    duel_ = *bracket.Next();
    ticket_ = bracket.Begin();
    if (!ticket_) return false;
    // The full roster was already reordered for the chosen player model.
    // Copy both from it before replacing either slot. Two drivers can have
    // the same car, and still need independent suspension and damage.
    const size_t a = size_t(duel_.first) % s.models_.size();
    const size_t b = size_t(duel_.second) % s.models_.size();
    const auto first = s.models_[a], second = s.models_[b];
    const auto i = s.OriginalModel(a), j = s.OriginalModel(b);
    s.models_ = {first, second};
    s.modelOrder_ = {i, j};
    s.RefreshCarContacts();
    LogInfo("[destruction] playoff round %zu duel %zu drivers %d and %d ticket %llu models %zu and %zu",
            duel_.round + 1, duel_.match + 1, duel_.first, duel_.second, ticket_, i, j);
    return true;
}

bool DestructionMatch::Init(ScreamerScene& s, const std::wstring& venue, bool autopilot, unsigned seed, const std::wstring& script)
{
    if (!s.draws_.empty() || s.CarCount() < 2 || s.atlasW_ != 256 || !CheckRoster(s, s.CarCount())) return false;
    if (!script.empty() && !input_.LoadScript(script)) return false;
    scene_ = &s;
    autopilot_ = autopilot || (bracket_ && !duel_.HasPlayer());
    seed_ = seed + unsigned(ticket_) * 31;
    venue_ = venue;
    const bool dock = venue == L"docks", banked = venue == L"bowl";
    radius_ = dock ? destruction::kDocksRadius : banked ? destruction::kBowlRadius : destruction::kStadiumRadius;
    if (dock) opponents_.cover = destruction::DockDetour;
    gridRadius_ = dock ? destruction::kDocksGridRadius : banked ? destruction::kBowlGridRadius : radius_;
    for (size_t k = 0; k < s.CarCount(); ++k)
    {
        const auto& m = s.models_[k % s.models_.size()];
        footprints_.push_back({m.halfW + std::abs(m.boxX), m.halfL + std::abs(m.boxZ)});
    }

    // The local pack supplies cars, independent of the chosen venue. Compact
    // it before cockpits are appended so their separate mesh offsets stay valid.
    s.KeepCarsOnly();
    s.lowTrack_ = {};
    s.lowExtras_.clear();
    s.scenery_.clear();
    s.sceneryPoses_.clear();
    s.tunnels_ = {};
    s.knock_ = {};
    s.fixtureAll_.clear();
    s.fixtureProp_.clear();
    const auto build = dock ? destruction::BuildDocks : banked ? destruction::BuildBowl : destruction::BuildStadium;
    if (venue == L"cross") circuit_ = destruction::BuildCross(s.vertices_, s.indices_, &s.atlas_);
    if (venue == L"merge") circuit_ = destruction::BuildMerge(s.vertices_, s.indices_, &s.atlas_);
    if (circuit_.GateCount()) radius_ = circuit_.radius;
    if (!PlaceGrid()) return false;
    auto stadium = circuit_.GateCount() ? std::move(circuit_.venue) : build(s.vertices_, s.indices_, &s.atlas_);
    s.atlasH_ = UINT(s.atlas_.size() / (4 * s.atlasW_));
    s.fixtureLights_ = std::move(stadium.lamps);
    s.track_ = stadium.mesh;
    CollisionWorld::BuildInput in;
    in.vertices = &s.vertices_;
    in.indices = &s.indices_;
    in.range = stadium.collision;
    in.keepNear.push_back({0, 0, 0});
    in.radius = radius_ + 2.0f;
    // Collapse the vertical collision quads to one radar segment apiece.
    // The decorative mesh and the source course have no say in this map.
    for (size_t i = in.range.indexStart; i + 2 < size_t(in.range.indexStart) + in.range.indexCount; i += 3)
    {
        const auto& a = s.vertices_[s.indices_[i]];
        if (std::abs(a.normal.y) > 0.1f) continue;
        const auto b = s.vertices_[s.indices_[i + 1]].pos;
        const auto c = s.vertices_[s.indices_[i + 2]].pos;
        const XMFLOAT3 v[] = {a.pos, b, c};
        for (int j = 0; j < 3; ++j)
        {
            const auto u = v[j], w = v[(j+1)%3], top = v[(j+2)%3];
            if (top.y > std::max(u.y, w.y) + 0.25f)
                walls_.push_back({u.x, u.z, w.x, w.z});
        }
    }
    s.world_.Build(in);
    if (s.world_.Empty()) return false;
    s.damage_.SetDestruction(true);

    for (auto& car : s.cars_) car.external = true;
    s.onReset = [this] { Reset(); };
    s.onStep = [this](float dt) { Drive(dt); };
    s.onTelemetry = [this](size_t slot, CarTelemetry& t) {
        if (slot != 0) return;
        t.rpm01 = round_.Rpm(t.rpm01);
        if (round_.Held()) t.gear = 0;
    };
    s.onCockpit = [this](size_t slot, CockpitInput& in) {
        if (slot != 0 || !round_.Held()) return;
        in.rpm01 = round_.Rpm(0);
        in.gear = 0;
    };
    s.onExternalContact = [this](size_t k, const XMFLOAT3& push, const XMFLOAT3& dv, float spin) {
        auto& car = scene_->cars_[k];
        car.pos.x += push.x;
        car.pos.z += push.z;
        car.extVel.x += dv.x;
        car.extVel.z += dv.z;
        car.extYawRate = std::clamp(car.extYawRate + spin, -6.0f, 6.0f);
        Align(k);
    };
    s.onMatchContacts = [this](float dt, size_t first) { Impact(dt, first); };
    s.onMatchCamera = [this](CameraMode mode) { Camera(mode); };
    return true;
}

bool DestructionMatch::PlaceGrid()
{
    if (circuit_.GateCount()) return circuit_.Grid(footprints_, seed_, match_, grid_);
    return destruction::BuildGrid(footprints_, gridRadius_, seed_, match_, grid_);
}

void DestructionMatch::Restart()
{
    ++match_;
    PlaceGrid();
    scene_->simTime_ = -1;
}

void DestructionMatch::Reset()
{
    auto& s = *scene_;
    RestoreDraws();
    round_ = {};
    intro_ = bracket_ ? 360 : 0;
    input_.RestartRace();
    const size_t count = grid_.size();
    damage_.Reset(count);
    opponents_.Reset(count, seed_ + match_);
    s.RepairDamage();
    s.damageTime_ = -1;
    s.followCar_ = 0;
    if (circuit_.GateCount())
    {
        score_.Reset(count, circuit_.GateCount(), laps_);
        deadline_ = uint64_t(laps_) * 120 * 120;
        gates_.resize(count);
        previous_.resize(count);
        progress_.assign(count, 0.f);
    }
    yaw_.resize(count);
    wheelRates_.assign(count, {});
    before_.resize(count);
    poses_.resize(count);
    control_.resize(count);
    for (size_t k = 0; k < count; ++k)
    {
        auto& c = s.cars_[k];
        const auto& start = grid_[k];
        c.finished = false;
        c.pos = start.position;
        if (venue_ == L"bowl") c.pos.y = destruction::BowlHeight(std::hypot(c.pos.x, c.pos.z));
        yaw_[k] = std::atan2(start.forward.x, start.forward.z);
        Align(k);
    }
    LogInfo("[destruction] %s seed %u match %u cars %zu player slot %u", WideToUtf8(venue_).c_str(), seed_, match_, count, grid_[0].slot);
}

void DestructionMatch::Align(size_t k)
{
    auto& c = scene_->cars_[k];
    XMFLOAT3 normal = {0, 1, 0};
    float height;
    if (scene_->world_.SurfaceHeight(c.pos.x, c.pos.z, c.pos.y, height, &normal)) c.pos.y = height;
    const auto up = XMLoadFloat3(&normal);
    const auto forward = XMVectorSet(std::sin(yaw_[k]), 0, std::cos(yaw_[k]), 0);
    const auto right = XMVector3Normalize(XMVector3Cross(up, forward));
    XMStoreFloat3(&c.right, right);
    c.up = normal;
    XMStoreFloat3(&c.fwd, XMVector3Cross(right, up));
    c.extVel.y = -(normal.x * c.extVel.x + normal.z * c.extVel.z) / std::max(0.5f, normal.y);
    XMStoreFloat4(&c.rot, XMQuaternionRotationMatrix(XMMATRIX(right, up, XMLoadFloat3(&c.fwd), XMVectorSet(0,0,0,1))));
}

void DestructionMatch::Capture()
{
    auto& s = *scene_;
    for (size_t k = 0; k < before_.size(); ++k)
    {
        const auto& c = s.cars_[k];
        const auto& m = s.models_[k % s.models_.size()];
        auto& b = before_[k];
        b.active = !c.finished;
        b.box = s.CarBox(k);
        b.vel = {c.extVel.x, c.extVel.z};
        b.yawRate = c.extYawRate;
        b.mass = m.mass;
        b.inertia = m.inertia;
    }
}

namespace
{
float Approach(float from, float to, float amount)
{
    return from + std::clamp(to - from, -amount, amount);
}
}

void DestructionMatch::Drive(float dt)
{
    auto& s = *scene_;
    Capture();
    if (intro_) return;
    if (round_.Held())
    {
        const float throttle = autopilot_ ? 1.f : input_.Poll(round_.Clock(), dt).raw.throttle;
        round_.RevOnGrid(throttle, dt);
        return;
    }
    if (!round_.Over())
    {
        for (size_t k = 0; k < gates_.size(); ++k)
        {
            previous_[k] = s.cars_[k].pos;
            const int next = score_.NextGate(k);
            if (next >= 0)
                gates_[k] = circuit_.Guide(unsigned(next), previous_[k], s.cars_[k].v,
                                           (unsigned(k) + seed_ + score_.CompletedLaps(k)) & 1);
        }
        opponents_.Decide(dt, float(round_.Clock()), before_, damage_, radius_, control_, gates_.empty() ? nullptr : &gates_);
        if (!autopilot_ && !damage_.Get(0).disabled)
        {
            const DriveInput in = input_.Poll(round_.Clock(), dt).drive;
            control_[0] = {in.throttle - in.brake, std::min(in.throttle, in.brake), in.steer, in.handbrake};
        }
    }

    for (size_t k = 0; k < s.CarCount(); ++k)
    {
        auto& c = s.cars_[k];
        const auto& m = s.models_[k % s.models_.size()];
        const auto& state = damage_.Get(k);
        if (c.finished && (round_.Over() || round_.ElapsedTicks() >= score_.Get(k).finishTick + 90))
        {
            c.extVel = {};
            c.extYawRate = c.v = 0;
            continue;
        }
        const bool coasting = state.disabled || round_.Over() || !before_[k].active;
        const auto input = coasting ? destruction::Control{} : control_[k];
        const float fx = std::sin(yaw_[k]), fz = std::cos(yaw_[k]);
        const float along = c.extVel.x * fx + c.extVel.z * fz;
        const float lateral = c.extVel.x * fz - c.extVel.z * fx;
        const float power = input.throttle * state.drive;
        const bool opposing = along * power < 0;
        const float limit = power < 0 ? 10.f : 31.f;
        const float accel = opposing ? 17.f : (power < 0 ? 7.f : 10.f);
        // Gravity projected down the bank. Brakes and rolling resistance
        // still hold a stationary car at the starting signal.
        const float downhill = c.up.x * fx + c.up.z * fz;
        float speed = along + 9.81f * c.up.y * downhill * dt;
        if (opposing || std::abs(along) < limit) speed += power * accel * dt;
        const float drag = coasting ? 4.5f : 0.6f + 0.0015f * speed * speed;
        speed = Approach(speed, 0, dt * (drag + input.brake * 17.f + (input.handbrake ? 9.f : 0)));
        const float side = Approach(lateral, 0, dt * (input.handbrake ? 6.f : 22.f));
        const float turn = std::min({std::abs(speed) * 0.19f, 1.9f, 18.f / std::max(1.f, std::abs(speed))});
        const float steer = input.steer * state.steering;
        const float target = std::copysign(turn, speed) * steer * (input.handbrake ? 1.65f : 1.f);
        c.extYawRate = Approach(c.extYawRate, target, dt * (coasting ? 3.0f : 6.0f));
        yaw_[k] += c.extYawRate * dt;
        c.extVel.x = fx * speed + fz * side;
        c.extVel.z = fz * speed - fx * side;
        c.pos.x += c.extVel.x * dt;
        c.pos.z += c.extVel.z * dt;
        Align(k);
        c.aLong = (speed - along) / dt;
        c.v = std::abs(speed);
        c.latVel = side;
        c.braking = !coasting && (opposing || input.brake > 0.1f || input.handbrake);
        c.throttle = std::abs(power);
        c.thrust = power > 0.8f;
        c.steer = Approach(c.steer, steer * 0.5f, dt * 4.f);
        c.slip = -std::atan2(side, std::max(1.f, c.v));
        float front = 0.4f, rear = 0.4f;
        for (const auto& w : m.wheels) (w.front ? front : rear) = w.radius;
        // Keep the signed rates for discs released at the end of this tick.
        // The dashboard speed loses the direction and the handbrake lock.
        wheelRates_[k] = {-speed / front, input.handbrake ? 0.f : -speed / rear};
        c.spinFront += wheelRates_[k].x * dt;
        c.spinRear += wheelRates_[k].y * dt;
    }
    Capture(); // after drive, before collision impulses
}

void DestructionMatch::Impact(float dt, size_t first)
{
    if (intro_) { --intro_; return; }
    if (round_.Held())
    {
        round_.Tick(damage_, grid_.size());
        return;
    }
    auto& s = *scene_;
    const bool live = !round_.Over();
    const auto previous = damage_.Knockouts().size();
    if (live) damage_.Step(dt, before_, s.contacts_, first);
    if (live && traceImpacts_)
        for (const auto& hit : damage_.Impacts())
        {
            const auto& ai = opponents_.Get(hit.carA);
            LogInfo("[destruction] impact tick %u cars %u/%d speed %.3f impulse %.3f action %d target %d",
                    round_.ElapsedTicks() + 1, hit.carA, int(hit.carB), hit.relSpeed, hit.impulse, int(ai.action), ai.target);
        }
    if (s.damage_.Ready())
    {
        for (size_t k = 0; k < poses_.size(); ++k)
        {
            auto& p = poses_[k];
            p = {};
            const auto& c = s.cars_[k];
            const XMMATRIX frame(XMLoadFloat3(&c.right), XMLoadFloat3(&c.up), XMLoadFloat3(&c.fwd),
                                 XMVectorSetW(XMLoadFloat3(&c.pos), 1));
            XMStoreFloat4x4(&p.body, s.BodyLocal(k) * frame);
            const auto& b = before_[k];
            p.velocity = {b.vel.x, c.extVel.y, b.vel.y};
            p.angularVelocity = {0, b.yawRate, 0};
            p.halfWidth = b.box.halfW;
            p.halfLength = b.box.halfL;
            p.mass = b.mass;
            p.finished = c.finished;
        }
        static const std::vector<ContactEvent> none;
        const auto& hits = live ? damage_.Impacts() : none;
        for (const auto& hit : hits)
            if (std::max(hit.relSpeed, hit.impulse) >= 22.f && hit.carA < poses_.size())
                s.FillDamageHubs(hit.carA, poses_[hit.carA], wheelRates_[hit.carA]);
        const auto before = s.damage_.Stats();
        s.damage_.StepDestruction(hits, poses_, s.simTime_, dt, circuit_.GateCount() ? 0.f : radius_, 0, delta_);
        const auto& after = s.damage_.Stats();
        if (before.chipsOff != after.chipsOff || before.lampsBroken != after.lampsBroken)
            LogInfo("[destruction] glass tick %u released chips %llu broken lamps %llu",
                    round_.ElapsedTicks() + 1, after.chipsOff, after.lampsBroken);
        if (before.partContacts != after.partContacts || before.carContacts != after.carContacts ||
            before.hubsOff != after.hubsOff)
            LogInfo("[destruction] debris tick %u released rims %llu contacts parts %llu cars %llu rims %llu",
                    round_.ElapsedTicks() + 1, after.hubsOff, after.partContacts, after.carContacts, after.hubContacts);
        for (size_t k = 0; k < std::min(delta_.size(), s.CarCount()); ++k)
        {
            s.cars_[k].extVel.x += delta_[k].x;
            s.cars_[k].extVel.z += delta_[k].z;
        }
    }
    if (!live) return;
    for (size_t i = previous; i < damage_.Knockouts().size(); ++i)
    {
        const auto& ko = damage_.Knockouts()[i];
        LogInfo("[destruction] KO tick %llu driver %d victim %u cause %d region %d",
                ko.step, ko.driver, ko.victim, int(ko.cause), int(ko.region));
    }
    if (circuit_.GateCount()) CheckGates(previous);
    else round_.Tick(damage_, grid_.size());
    if (bracket_)
    {
        const auto& a = damage_.Get(0);
        const auto& b = damage_.Get(1);
        const bool timeout = !round_.Over() && round_.ElapsedTicks() >= destruction::kDuelTicks;
        if (timeout)
            round_.Resolve(destruction::DecideDuel(true, true, a.damage, b.damage, round_.ElapsedTicks()));
        if (round_.Over() && bracket_->Finish(ticket_, !a.disabled, !b.disabled, timeout, a.damage, b.damage))
        {
            LogInfo("[destruction] ticket %llu winner %d champion %d timeout %d damage %u/%u",
                    ticket_, bracket_->Previous()->winner, bracket_->Champion(), int(timeout),
                    destruction::DamagePercent(a.damage), destruction::DamagePercent(b.damage));
        }
    }
    s.followCar_ = round_.Focus();
    if (round_.Over())
        LogInfo("[destruction] result %d at %.3f s debris %zu", round_.Result(), round_.Clock(), s.damage_.DebrisCount());
}

void DestructionMatch::Spectate()
{
    if (circuit_.GateCount())
    {
        if (score_.Get(0).Active()) return;
        for (size_t i = 1; i < grid_.size(); ++i)
        {
            const size_t slot = (round_.Focus() + i) % grid_.size();
            if (score_.Get(slot).Active()) { round_.Watch(slot); break; }
        }
    }
    else round_.Next(damage_, grid_.size());
    scene_->followCar_ = round_.Focus();
}

void DestructionMatch::RestoreDraws()
{
    for (const auto& item : fading_)
    {
        auto& d = scene_->draws_[item.draw];
        d.tint.w = item.opacity;
        const uint32_t mask = kDrawGhost | kDrawHidden;
        d.flags = (d.flags & ~mask) | (item.flags & mask);
    }
    fading_.clear();
}

void DestructionMatch::Camera(CameraMode mode)
{
    auto& s = *scene_;
    // Classified cars coast out of view. Leave wrecks solid, and keep the
    // last finisher visible behind the result board.
    RestoreDraws();
    if (circuit_.GateCount())
        for (size_t k = 0; k < s.carDrawStart_.size(); ++k)
        {
            if (!s.cars_[k].finished || (round_.Over() && s.followCar_ == k)) continue;
            const size_t end = k + 1 < s.carDrawStart_.size() ? s.carDrawStart_[k+1] : s.carDrawsEnd_;
            const float coverage = 0.75f - float(round_.ElapsedTicks() - score_.Get(k).finishTick) / 120.f;
            for (size_t i = s.carDrawStart_[k]; i < end; ++i)
            {
                auto& d = s.draws_[i];
                fading_.push_back({i, d.tint.w, d.flags});
                if (round_.Over() || coverage <= 0) d.flags |= kDrawHidden;
                else { d.flags |= kDrawGhost; d.tint.w = -coverage; }
            }
        }
    if (mode == CameraMode::Interior) return;
    const auto& c = s.cars_[s.followCar_];
    auto& cam = s.camera_;
    if (mode == CameraMode::Chase)
    {
        const XMVECTOR p = XMLoadFloat3(&c.pos), dir = XMLoadFloat3(&c.fwd);
        XMStoreFloat3(&cam.eye, p - dir * 8.3f + XMVectorSet(0, 3.2f, 0, 0));
        XMStoreFloat3(&cam.target, p + dir * 5.2f + XMVectorSet(0, 0.9f, 0, 0));
    }
    else if (mode == CameraMode::Static)
    {
        cam.eye = {0, radius_ * 1.15f, -radius_ * 0.7f};
        cam.target = {0, 0, 0};
        cam.fovY = XMConvertToRadians(82.f);
    }
    if (!circuit_.GateCount()) cam.eye = destruction::ClampToArena(cam.eye, radius_);
    if (venue_ == L"docks")
    {
        const XMFLOAT3 anchor{c.pos.x, c.pos.y + 1.1f, c.pos.z};
        const float clear = destruction::DockSight(anchor, cam.eye);
        if (clear < 1)
        {
            XMStoreFloat3(&cam.eye, XMVectorLerp(XMLoadFloat3(&anchor), XMLoadFloat3(&cam.eye), clear));
            cam.eye.y += 4.f * (1 - clear);
        }
    }
    float h;
    if (s.world_.SurfaceHeight(cam.eye.x, cam.eye.z, c.pos.y, h)) cam.eye.y = std::max(cam.eye.y, h + 0.65f);
}

void DestructionMatch::CheckGates(size_t previous)
{
    const auto tick = uint64_t(std::llround(round_.Clock() * 120)) + 1;
    const size_t count = grid_.size();
    for (size_t i = previous; i < damage_.Knockouts().size(); ++i)
    {
        const auto& ko = damage_.Knockouts()[i];
        score_.Knockout(tick, ko.victim, ko.driver);
    }
    for (size_t k = 0; k < count; ++k)
    {
        const int gate = score_.NextGate(k);
        if (gate < 0) continue;
        const auto& car = scene_->cars_[k];
        if (circuit_.Crossed(unsigned(gate), previous_[k], car.pos))
        {
            score_.Cross(k, unsigned(gate), tick);
            if (score_.Get(k).finished)
            {
                scene_->cars_[k].finished = true;
                deadline_ = std::min(deadline_, tick + 30 * 120);
            }
            const auto& leg = circuit_.legs[size_t(gate)];
            if (traceImpacts_ && !leg.alternate.empty())
            {
                const auto distance = [&](const destruction::Section& end) {
                    return std::hypot(end.centre.x - car.pos.x, end.centre.y - car.pos.z);
                };
                LogInfo("[destruction] fork car %zu gate %d lane %d tick %llu", k, gate,
                        int(distance(leg.alternate.back()) < distance(leg.line.back())), tick);
            }
            if (gate == 0 || unsigned(gate + 1) == circuit_.GateCount())
                LogInfo("[destruction] gate %d car %zu lap %u tick %llu", gate, k, score_.CompletedLaps(k), tick);
        }
        progress_[k] = circuit_.Progress(unsigned(score_.NextGate(k)), car.pos);
        if (tick % 1200 == 0)
            LogInfo("[destruction] car %zu gate %d pos %.1f %.1f speed %.1f health %.2f",
                    k, score_.NextGate(k), car.pos.x, car.pos.z, car.v, 1 - damage_.Get(k).damage);
    }
    if (tick >= deadline_) score_.Cutoff(tick);
    size_t focus = round_.Focus();
    if (!score_.Complete() && !score_.Get(focus).Active())
        for (size_t k = 0; k < count; ++k)
            if (score_.Get(k).Active()) { focus = k; break; }
    int winner = -1;
    if (score_.Complete())
    {
        for (auto rule : {destruction::CircuitRule::Penalty, destruction::CircuitRule::RequireKnockout})
        {
            const auto outcome = score_.Classify(rule, kPenaltyTicks);
            if (rule == rule_) winner = outcome.winner;
            LogInfo("[destruction] circuit rule %d result %d winner %d", int(rule), int(outcome.result), outcome.winner);
            for (const auto& row : outcome.rows)
                LogInfo("[destruction] driver %zu rank %zu finish %llu penalty %llu KO %zu gates %llu",
                        row.slot, row.rank, row.finishTick, row.penaltyTicks, row.knockouts, row.gates);
        }
    }
    round_.RaceTick(score_.Complete(), winner, focus);
}
