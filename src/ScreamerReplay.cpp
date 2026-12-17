// Screamer 1's replay on the scene (S1-072 increment 6, src/S1Replay.h): a frame of the race recorded as drawn, and the
// recording drawn again in place of the simulation.
#include "ScreamerScene.h"
#include "S1Replay.h"

using namespace DirectX;

// A stable FNV-1a fingerprint of the standing instances, including lamp ordering.
// A texture backend change leaves the same world positions and geometry.
uint64_t s1replay::PropSignature(const KnockProps& props)
{
    uint64_t hash = 14695981039346656037ull;
    auto add = [&](const auto& value) {
        const auto* bytes = reinterpret_cast<const unsigned char*>(&value);
        for (size_t i = 0; i < sizeof(value); ++i) hash = (hash ^ bytes[i]) * 1099511628211ull;
    };
    for (size_t i = 0; i < props.Count(); ++i)
    {
        const auto& p = props.Get(i);
        add(p.base);
        add(p.placement);
        add(p.yaw);
        add(p.radius);
        add(p.height);
        add(p.mesh.indexCount);
        add(uint32_t(p.vertices.size()));
        for (const auto& point : p.vertices) add(point);
    }
    return hash ? hash : 1;
}

void ScreamerScene::CaptureReplay(S1Replay& out, double clock, double sceneTime)
{
    if (!out.Begin(clock, sceneTime, cars_.size())) return;
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const CarState& c = cars_[k];
        S1ReplayCar r;
        const XMFLOAT3* v[5] = {&c.pos, &c.fwd, &c.right, &c.up, &c.extVel};
        float* o[5] = {r.pos, r.fwd, r.right, r.up, r.vel};
        for (int i = 0; i < 5; ++i)
        {
            o[i][0] = v[i]->x;
            o[i][1] = v[i]->y;
            o[i][2] = v[i]->z;
        }
        r.s = c.s;
        r.v = c.v;
        r.latVel = c.latVel;
        r.roll = c.roll;
        r.pitch = c.pitch;
        r.steer = c.steer;
        r.slip = c.slip;
        r.wheelspin = c.wheelspin;
        r.aLong = c.aLong;
        r.spinFront = c.spinFront;
        r.spinRear = c.spinRear;
        r.throttle = c.throttle;
        r.lean = LeanScale(k);
        r.path = uint32_t(c.path);
        r.flags = (c.external ? S1ReplayCar::kExternal : 0u) | (c.braking ? S1ReplayCar::kBraking : 0u) |
                  (c.thrust ? S1ReplayCar::kThrust : 0u);
        if (k < susp_.size() && susp_[k].ready)
        {
            const SuspensionState& s = susp_[k];
            r.flags |= S1ReplayCar::kSprung;
            r.heave = s.heave;
            r.bodyPitch = s.pitch;
            r.bodyRoll = s.roll;
            for (int i = 0; i < 4; ++i) r.wheelY[i] = s.wheelY[i];
        }
        out.AddCar(r);
    }
    // This update's contacts (the damage and the environment's marks took them).
    for (const ContactEvent& e : contacts_) out.AddContact(e);
    // The knock-over props that moved since the last recorded frame.
    if (out.Frames() == 1 && out.header.propLayout)
    {
        out.header.propCount = uint32_t(knock_.Count());
        out.header.propSignature = s1replay::PropSignature(knock_);
    }
    if (out.Frames() == 1 || replaySeen_.size() != knock_.Count())
    {
        replaySeen_.assign(knock_.Count(), S1ReplayProp());
        for (size_t i = 0; i < replaySeen_.size(); ++i) replaySeen_[i].index = uint32_t(i);
    }
    for (size_t i = 0; i < knock_.Count(); ++i)
    {
        const KnockProps::Prop& p = knock_.Get(i);
        S1ReplayProp& seen = replaySeen_[i];
        if (seen.Update(uint32_t(p.state), p.axis, p.angle, p.offset)) out.AddProp(seen);
    }
}

void ScreamerScene::ShowReplay(const S1Replay* replay, double clock)
{
    if (replay != replay_) replayShown_ = -1;
    replay_ = replay && !replay->Empty() && replay->CarCount() == cars_.size() ? replay : nullptr;
    replayClock_ = clock;
}

void ScreamerScene::ApplyReplay(double t)
{
    const S1Replay& r = *replay_;
    size_t a = 0, b = 0;
    float f = 0.0f;
    r.Locate(replayClock_, a, b, f);
    bool props = false;
    const bool advancing = replayShown_ >= 0 && size_t(replayShown_) < a;
    r.ApplyEvents(a, replayShown_,
        [&] {
            // Reset the complete pose before rebuilding from the first recorded change.
            if (knock_.Count())
            {
                knock_.Reset();
                props = true;
            }
            ResetEnvironment();
        },
        [&](const ContactEvent& contact) { contacts_.push_back(contact); },
        [&](const S1ReplayProp& p) {
            if (advancing && p.index < knock_.Count() && knock_.Get(p.index).Loose() &&
                knock_.Get(p.index).state == KnockProps::Prop::State::Standing && p.state)
                ++propCues_;
            knock_.SetPose(p.index, KnockProps::Prop::State(p.state), XMFLOAT3(p.axis[0], p.axis[1], p.axis[2]),
                           p.angle, p.offset);
            props = true;
        });
    if (props) UpdateKnockLights();
    // Every car as recorded (between two frames: interpolated).
    susp_.resize(cars_.size());
    leanScale_.resize(cars_.size(), 1.0f);
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const S1ReplayCar c = S1Replay::Blend(r.Car(a, k), r.Car(b, k), f);
        CarState& s = cars_[k];
        s.pos = XMFLOAT3(c.pos[0], c.pos[1], c.pos[2]);
        s.fwd = XMFLOAT3(c.fwd[0], c.fwd[1], c.fwd[2]);
        s.right = XMFLOAT3(c.right[0], c.right[1], c.right[2]);
        s.up = XMFLOAT3(c.up[0], c.up[1], c.up[2]);
        s.extVel = XMFLOAT3(c.vel[0], c.vel[1], c.vel[2]);
        s.s = c.s;
        s.v = c.v;
        s.latVel = c.latVel;
        s.roll = c.roll;
        s.pitch = c.pitch;
        s.steer = c.steer;
        s.slip = c.slip;
        s.wheelspin = c.wheelspin;
        s.aLong = c.aLong;
        s.spinFront = c.spinFront;
        s.spinRear = c.spinRear;
        s.throttle = c.throttle;
        s.path = c.path < paths_.size() ? size_t(c.path) : size_t(0);
        s.external = (c.flags & S1ReplayCar::kExternal) != 0;
        s.braking = (c.flags & S1ReplayCar::kBraking) != 0;
        s.thrust = (c.flags & S1ReplayCar::kThrust) != 0;
        leanScale_[k] = c.lean;
        {
            SuspensionState& q = susp_[k];
            q.ready = (c.flags & S1ReplayCar::kSprung) != 0;
            q.contactHeave = q.heave = c.heave;
            q.contactPitch = q.pitch = c.bodyPitch;
            q.contactRoll = q.roll = c.bodyRoll;
            for (int i = 0; i < 4; ++i) q.wheelY[i] = c.wheelY[i];
        }
    }
    simTime_ = t;
}
