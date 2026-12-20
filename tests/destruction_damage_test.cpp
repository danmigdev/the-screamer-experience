#include "DestructionDamage.h"
#include "CarCollision.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace
{
using Damage = DestructionDamage;
using Cause = Damage::Cause;
using Region = Damage::Region;
constexpr float dt = 1.0f / 120.0f;
constexpr float rearKO = 110; // synthetic closing speed that only defeats the rear
constexpr float doubleKO = 130;

void Check(bool ok, const char* message)
{
    if (!ok)
    {
        std::fprintf(stderr, "Destruction damage failure: %s\n", message);
        std::exit(1);
    }
}

CarBody Car(float z, float speed)
{
    CarBody body;
    body.box.halfW = 1.0f;
    body.box.halfL = 2.0f;
    body.box.base = {0, 0, z};
    body.box.right = {1, 0, 0};
    body.box.fwd = {0, 0, 1};
    body.box.up = {0, 1, 0};
    body.vel = {0, speed};
    return body;
}

ContactEvent Hit(uint32_t from, uint32_t to, float z, float speed)
{
    return {from, to, {0, 0, z}, {0, 0, -1}, speed, speed * 0.6f, to == UINT32_MAX ? 1u : 0u};
}

void PairAndRegions()
{
    Damage d;
    d.Reset(2);
    std::vector<CarBody> frame{Car(0, 20), Car(4, 0)};
    const auto hit = Hit(0, 1, 2, 20);
    auto other = Hit(1, 0, 2, 20);
    other.normal.z = 1;
    other.impulse = 8;
    d.Step(dt, frame, {other, hit, other, hit});
    Check(d.Impacts().size() == 2 && d.Impacts()[0].carA == 0 && d.Impacts()[1].carA == 1 &&
          d.Impacts()[0].normal.z == -1 && d.Impacts()[1].normal.z == 1, "one hit on both sides");
    Check(d.Impacts()[0].impulse == hit.impulse && d.Impacts()[1].impulse == other.impulse, "individual impulses");
    const auto front = d.Get(0), rear = d.Get(1);
    // The same square 20 m/s blow used to cost 27.88% at the nose and 35.7% at the rear.
    const auto reduced = [](float loss, float original) { return std::abs(loss - original / 3 * 0.34f) < 1e-6f; };
    Check(reduced(front.damage, 0.2788f) && reduced(rear.damage, 0.357f), "34 percent of the previous mechanical loss");
    Check(reduced(1 - front.steering, 0.2788f * 0.72f) && reduced(1 - rear.drive, 0.357f * 0.8f),
          "steering and drive lose the same proportion");
    Check(front.damage > 0 && front.damage < rear.damage && rear.damage < 1, "different bumper protection");
    Check(front.steering < front.drive && rear.drive < rear.steering && front.drive < 1 && rear.steering < 1,
          "steering and drive fail progressively by region");
    Check(d.Running() == 2 && d.SoleSurvivor() == -1 && d.Knockouts().empty(), "stopped car still in play");
    for (int tick = 0; tick < 240; ++tick) d.Step(dt, frame, {hit});
    Check(d.Get(0).damage == front.damage && d.Get(1).damage == rear.damage && d.Impacts().empty(),
          "continuous contact is not repeated damage");
    auto scrape = hit;
    scrape.type = 2;
    for (int tick = 0; tick < 60; ++tick) d.Step(dt, frame, {scrape});
    d.Step(dt, frame, {hit});
    Check(d.Get(0).damage == front.damage, "sliding along the contact does not rearm it");
    d.Reset(2);
    d.Step(dt, frame, {scrape});
    Check(d.Get(1).damage == 0 && d.Impacts().empty(), "scrapes have no mechanical onset");
    frame[0].vel.x = 40;
    d.Step(dt, frame, {hit});
    Check(d.Get(0).damage > 0 && d.Get(0).damage < front.damage, "glancing hit loses less at equal closing speed");
    d.Reset(2);
    frame[0].vel.x = 0;
    frame[1].box.right = {0, 0, -1};
    frame[1].box.fwd = {1, 0, 0};
    frame[1].box.base.z = 3;
    d.Step(dt, frame, {hit});
    Check(reduced(d.Get(1).damage, 0.408f) && d.Get(1).damage > rear.damage, "side identified in the victim frame");
    d.Reset(2);
    d.Step(dt, frame, {Hit(0, UINT32_MAX, 2, 50)});
    Check(reduced(d.Get(0).damage, 1.558f) && d.Running() == 2, "reduce wall damage before the terminal cap");
}

void TapsAndRestart()
{
    Damage d;
    d.Reset(2);
    const std::vector<CarBody> frame{Car(0, 15), Car(4, 0)};
    auto hit = Hit(0, 1, 2, 15);
    d.Step(dt, frame, {hit});
    const float one = d.Get(1).damage;
    for (int tick = 0; tick < 10; ++tick) d.Step(dt, frame, {});
    d.Step(dt, frame, {hit});
    Check(d.Get(1).damage == one, "brief solver separation");
    // At 15 m/s the previous tuning took 15 separated hits. The rear now
    // loses 2.40975% per tap, so it remains mobile until the 42nd.
    Check(std::abs(one - 0.0240975f) < 1e-6f, "rear damage per separated tap");
    for (int tap = 2; tap <= 42; ++tap)
    {
        Check(d.Running() == 2 && d.Knockouts().empty(), "both cars survive 41 taps");
        for (int tick = 0; tick < 48; ++tick) d.Step(dt, frame, {});
        d.Step(dt, frame, {hit});
    }
    Check(d.Get(1).disabled && d.Get(1).damage == 1 && d.Get(1).drive == 0 && d.Get(1).steering == 0,
          "repeated separate impacts disable propulsion and steering");
    Check(d.Running() == 1 && d.SoleSurvivor() == 0 && d.Get(0).knockouts == 1, "one remaining driver");
    Check(d.Knockouts().size() == 1 && d.Knockouts()[0].driver == 0 && d.Knockouts()[0].victim == 1 &&
          d.Knockouts()[0].cause == Cause::Impact && d.Knockouts()[0].region == Region::Rear, "direct credit");
    d.Step(0.5f, frame, {});
    d.Step(dt, frame, {hit});
    Check(d.Get(0).knockouts == 1 && d.Knockouts().size() == 1, "no second elimination of a wreck");
    d.Reset(2);
    Check(d.Get(0).knockouts == 0 && d.Get(1).drive == 1 && d.Get(1).steering == 1 && d.Get(1).damage == 0 &&
          d.Running() == 2 && d.Knockouts().empty() && d.Impacts().empty(), "restart clears every match result");
    d.Step(dt, frame, {hit});
    Check(d.Get(1).damage == one, "restart also clears contact latches");
}

void CreditAndSurvival()
{
    for (uint32_t attacker : {0u, 1u})
    {
        Damage d;
        d.Reset(2);
        std::vector<CarBody> frame(2);
        frame[attacker] = Car(0, rearKO);
        frame[1 - attacker] = Car(4, 0);
        d.Step(dt, frame, {Hit(attacker, 1 - attacker, 2, rearKO)});
        Check(d.SoleSurvivor() == int(attacker) && d.Get(attacker).knockouts == 1, "same rule in either slot");
    }
    Damage d;
    d.Reset(2);
    d.Step(dt, {Car(0, 80), Car(4, 0)}, {Hit(0, 1, 2, 80)});
    Check(d.Running() == 2 && d.Knockouts().empty(), "both cars survive the former double knockout speed");
    d.Reset(2);
    d.Step(dt, {Car(0, doubleKO), Car(4, 0)}, {Hit(0, 1, 2, doubleKO)});
    Check(d.Running() == 0 && d.SoleSurvivor() == -1 && d.Knockouts().size() == 2, "double knockout");
    Check(d.Knockouts()[0].step == d.Knockouts()[1].step && d.Knockouts()[0].driver == -1 &&
          d.Knockouts()[0].cause == Cause::Unassisted && d.Get(1).knockouts == 0 && d.Get(0).knockouts == 1,
          "neither the rammer nor the parked victim gets credit for the rammer's own loss");
    d.Reset(3);
    d.Step(dt, {Car(0, doubleKO / 2), Car(4, -doubleKO / 2), Car(9, 0)}, {Hit(0, 1, 2, doubleKO)});
    Check(d.SoleSurvivor() == 2 && d.Get(0).knockouts == 1 && d.Get(1).knockouts == 1,
          "simultaneous mutual hit leaves stationary third driver eligible");
    d.Reset(3);
    const std::vector<CarBody> frame{Car(0, 0), Car(4, rearKO), Car(8, 0)};
    d.Step(dt, frame, {Hit(0, UINT32_MAX, 2, doubleKO)});
    Check(d.Running() == 2 && d.SoleSurvivor() == -1, "match can continue without the player");
    d.Step(dt, frame, {Hit(1, 2, 6, rearKO)});
    Check(d.SoleSurvivor() == 1 && d.Get(1).knockouts == 1, "opponent wins after player loss");
}

void Assists()
{
    Damage d;
    const auto shove = Hit(0, 1, 2, 8);
    const auto wall = Hit(1, UINT32_MAX, 6, doubleKO);
    const auto chain = Hit(1, 2, 6, rearKO);
    const std::vector<CarBody> frame{Car(0, 8), Car(4, 0), Car(8, 0)};
    for (bool reverse : {false, true})
    {
        d.Reset(3);
        auto events = std::vector<ContactEvent>{shove, wall};
        if (reverse) std::reverse(events.begin(), events.end());
        d.Step(dt, frame, events);
        Check(d.Knockouts().size() == 1 && d.Knockouts()[0].driver == 0 &&
              d.Knockouts()[0].cause == Cause::WallPush, "same-tick wall push independent of order");
        d.Reset(3);
        events = {shove, chain};
        if (reverse) std::reverse(events.begin(), events.end());
        d.Step(dt, frame, events);
        Check(d.Knockouts().size() == 1 && d.Knockouts()[0].driver == 0 &&
              d.Knockouts()[0].victim == 2 && d.Knockouts()[0].cause == Cause::Chain, "same-tick chain credit");
    }
    for (bool expired : {false, true})
    {
        d.Reset(3);
        d.Step(dt, frame, {shove});
        for (int i = 0; i < (expired ? 190 : 140); ++i) d.Step(dt, frame, {});
        d.Step(dt, frame, {wall});
        Check(d.Knockouts().size() == 1 && d.Knockouts()[0].driver == (expired ? -1 : 0),
              "wall assist window uses elapsed simulation time");
    }
    d.Reset(3);
    d.Step(dt, frame, {shove});
    auto rebound = wall;
    rebound.position.z = 2;
    rebound.normal.z = 1;
    d.Step(dt, frame, {rebound});
    Check(d.Knockouts()[0].cause == Cause::Unassisted, "unrelated direction is not an assist");
    d.Reset(3);
    d.Step(dt, frame, {shove});
    d.Step(1.0f, frame, {});
    d.Step(dt, {Car(0, 0), Car(4, 10), Car(8, 0)}, {Hit(1, 2, 6, 10)});
    d.Step(0.6f, frame, {});
    d.Step(dt, frame, {Hit(2, UINT32_MAX, 10, doubleKO)});
    Check(d.Knockouts()[0].driver == -1, "intervening push cannot extend the original driver's assist");
}

Damage Replay(int framesPerSecond)
{
    Damage d;
    d.Reset(3);
    const std::vector<CarBody> bodies{Car(0, 50), Car(4, 0), Car(8, 0)};
    int step = 0;
    for (int frame = 1; frame <= 3 * framesPerSecond; ++frame)
    {
        std::vector<ContactEvent> events;
        while (step < frame * 120 / framesPerSecond)
        {
            const size_t first = events.size();
            if (step % 80 < 3) events.push_back(Hit(0, 1, 2, 50));
            if (step == 182) events.push_back(Hit(2, UINT32_MAX, 10, doubleKO));
            d.Step(dt, bodies, events, first);
            ++step;
        }
    }
    return d;
}

void RenderRates()
{
    const auto baseline = Replay(120);
    Check(baseline.Knockouts().size() == 2 && baseline.SoleSurvivor() == 0, "fixed-step reference");
    for (int fps : {24, 30, 60, 144})
    {
        const auto run = Replay(fps);
        Check(run.SoleSurvivor() == baseline.SoleSurvivor() && run.Knockouts().size() == baseline.Knockouts().size(),
              "same outcome across frame rates");
        for (size_t i = 0; i < 3; ++i)
        {
            const auto& a = baseline.Get(i);
            const auto& b = run.Get(i);
            Check(a.drive == b.drive && a.steering == b.steering && a.damage == b.damage &&
                  a.knockouts == b.knockouts && a.disabled == b.disabled, "same damage across frame rates");
        }
        for (size_t i = 0; i < run.Knockouts().size(); ++i)
        {
            const auto& a = baseline.Knockouts()[i];
            const auto& b = run.Knockouts()[i];
            Check(a.step == b.step && a.driver == b.driver && a.victim == b.victim &&
                  a.cause == b.cause && a.region == b.region, "same knockout log across frame rates");
        }
    }
}
} // namespace

int main()
{
    PairAndRegions();
    TapsAndRestart();
    CreditAndSurvival();
    Assists();
    RenderRates();
    std::puts("Destruction mechanical damage tests passed.");
    return 0;
}
