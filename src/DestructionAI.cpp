#include "DestructionAI.h"
#include <CarCollision.h>
#include "DestructionDamage.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace destruction
{
namespace
{
using V = DirectX::XMFLOAT2;
V operator+(V a, V b) { return {a.x + b.x, a.y + b.y}; }
V operator-(V a, V b) { return {a.x - b.x, a.y - b.y}; }
V operator*(V a, float scale) { return {a.x * scale, a.y * scale}; }
float Dot(V a, V b) { return a.x * b.x + a.y * b.y; }
float Length(V a) { return std::sqrt(Dot(a, a)); }
V Unit(V a) { return a * (1.0f / std::max(Length(a), 0.01f)); }
V Ground(DirectX::XMFLOAT3 v) { return {v.x, v.z}; }
float Sign(float v) { return v < 0 ? -1.0f : 1.0f; }

// Stable decisions for a seed without consuming the ordinary race AI's random stream.
uint32_t Mix(uint32_t x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    return x ^ (x >> 16);
}

float Angle(V forward, V right, V to)
{
    return std::atan2(Dot(to, right), Dot(to, forward));
}

// Aim beside the first wreck obstructing the line of attack. A target
// behind it remains a possibility when there are no better opponents.
bool Detour(V origin, V& to, float width, float radius, const std::vector<CarBody>& cars,
            const DestructionDamage& damage, float preferred)
{
    const V ahead = Unit(to), right{ahead.y, -ahead.x};
    float nearest = Length(to);
    bool blocked = false;
    for (size_t j = 0; j < cars.size(); ++j)
    {
        if (!cars[j].active || !damage.Get(j).disabled) continue;
        const auto& box = cars[j].box;
        const V delta = Ground(box.base) - origin;
        const float reach = Dot(delta, ahead), side = Dot(delta, right);
        const float clearance = width + box.halfW * std::abs(Dot(right, Ground(box.right))) +
                                box.halfL * std::abs(Dot(right, Ground(box.fwd))) + 0.65f;
        if (reach <= 0 || reach >= nearest || std::abs(side) >= clearance) continue;
        nearest = reach;
        const float turn = std::abs(side) > 0.1f ? -Sign(side) : preferred;
        to = delta + right * (turn * clearance);
        if (radius > 0 && Length(origin + to) + width > radius) to = delta - right * (turn * clearance);
        blocked = true;
    }
    return blocked;
}

struct Plan
{
    int target = -1;
    V to = {};
    float cost = std::numeric_limits<float>::max();
    float threat = 0, dodge = 0;
};

Plan Choose(size_t slot, const std::vector<CarBody>& cars, const DestructionDamage& damage,
            const Gate* gate, float radius, uint32_t style, int previous)
{
    const auto& me = cars[slot];
    const V pos = Ground(me.box.base), fwd = Ground(me.box.fwd), right = Ground(me.box.right);
    const float speed = Length(me.vel);
    const float hurt = damage.Get(slot).damage;
    Plan result;
    if (gate)
    {
        result.to = gate->centre - pos;
        // Steer around a wreck even when there is no reachable rival to attack.
        // A full-lock swerve into a wall at racing speed can block a corner
        // for the whole field. Keep the detour within a reachable corridor.
        const V course = result.to;
        if (Detour(pos, result.to, me.box.halfW, radius, cars, damage, style & 1 ? 1.f : -1.f))
        {
            const V forward = Unit(course), side{forward.y, -forward.x};
            const float distance = std::max(Dot(forward, result.to), std::min(Length(course), 0.6f * speed));
            const float space = std::max(0.f, gate->halfWidth - me.box.halfW);
            const float shift = std::clamp(Dot(side, result.to), -space, space);
            result.to = forward * distance + side * shift;
        }
    }
    for (size_t j = 0; j < cars.size(); ++j)
    {
        if (j == slot || !cars[j].active || damage.Get(j).disabled) continue;
        const auto& other = cars[j];
        const V delta = Ground(other.box.base) - pos;
        const V dir = Unit(delta);
        const float incoming = -Dot(other.vel, dir);
        const V relative = me.vel - other.vel;
        const float crossing = Dot(delta, relative) / std::max(1.0f, Dot(relative, relative));
        // A fast approach on a collision course merits a short swerve.
        // A healthy driver can still accept an even head-on exchange.
        if (incoming > std::max(7.0f, speed * (1.25f - hurt)) && crossing > 0.15f && crossing < 1.05f &&
            Length(delta - relative * crossing) < me.box.halfW + other.box.halfW && incoming > result.threat)
        {
            result.threat = incoming;
            const float side = Dot(right, delta - relative * crossing);
            result.dodge = std::abs(side) > 0.1f ? -Sign(side) : (style & 1 ? 1.0f : -1.0f);
        }

        const float distance = Length(delta);
        const float lead = std::min(1.65f, distance / std::max(11.0f, speed + 4.0f + incoming));
        V aim = Ground(other.box.base) + other.vel * lead;
        const float edge = radius - other.box.halfL;
        if (edge > 0 && Length(aim) > edge) aim = Unit(aim) * edge;
        V to = aim - pos;
        const bool blocked = Detour(pos, to, me.box.halfW, radius, cars, damage, style & 1 ? 1.0f : -1.0f);
        if (gate)
        {
            const V leg = gate->centre - pos, lane = Unit(leg);
            const float along = Dot(to, lane);
            if (along <= 0 || along >= Length(leg) || Length(to - lane * along) > gate->halfWidth ||
                Dot(Unit(to), lane) < 0.75f || blocked) continue;
        }

        const float turn = std::abs(Angle(fwd, right, to));
        const float turnCost = turn * (5.0f + speed * 0.45f) / std::max(0.25f, damage.Get(slot).steering);
        const float risk = std::max(0.0f, incoming) * (0.25f + hurt);
        const float opportunity = damage.Get(j).damage * 4.0f + 3.0f * (1.0f - std::abs(Dot(dir, Ground(other.box.fwd))));
        const float variation = float(Mix(style ^ uint32_t(j)) & 255) / 128.0f;
        float cost = Length(to) + turnCost + risk - opportunity + variation;
        if (int(j) == previous) cost -= 3.0f;
        if (blocked) cost += 32.0f;
        if (cost < result.cost)
        {
            result.cost = cost;
            result.target = int(j);
            result.to = to;
        }
    }
    return result;
}

Control Pursue(float angle, float speed, float steering, bool cautious)
{
    const float yaw = std::min(1.9f, 18.0f / std::max(1.0f, std::abs(speed))) * steering;
    const float steer = std::clamp(angle / std::max(0.15f, yaw * 0.45f), -1.0f, 1.0f);
    // Slow down enough to turn under the normal lateral grip limit.
    // Accelerate through the last part of the approach once lined up.
    const float turn = std::abs(angle);
    const float desired = std::clamp(7.0f + 9.0f * steering / std::max(0.1f, turn), 8.0f, cautious ? 15.0f : 31.0f);
    const float brake = std::clamp((speed - desired) * 0.24f, 0.0f, 1.0f);
    return {brake > 0 ? 0.0f : 1.0f, brake, steer, turn > 1.9f && speed > 13};
}
} // namespace

void OpponentAI::Reset(size_t count, uint32_t seed)
{
    drivers_.assign(count, Driver{});
    for (size_t i = 0; i < count; ++i) drivers_[i].style = Mix(seed + uint32_t(i) + 1);
}

void OpponentAI::Decide(float dt, float secondsAfterGreen, const std::vector<CarBody>& bodies,
                        const DestructionDamage& damage, float radius, std::vector<Control>& outputs,
                        const std::vector<Gate>* gates)
{
    outputs.assign(bodies.size(), Control{});
    if (!(dt > 0) || drivers_.size() != bodies.size() || (gates && gates->size() != bodies.size())) return;
    for (size_t i = 0; i < bodies.size(); ++i)
    {
        auto& d = drivers_[i];
        auto& decision = d.decision;
        auto& control = outputs[i];
        const auto& car = bodies[i];
        const auto& health = damage.Get(i);
        if (health.disabled || !car.active || secondsAfterGreen < 0)
        {
            decision = {-1, health.disabled ? Action::Disabled : Action::Hold, 0};
            continue;
        }
        const V pos = Ground(car.box.base), fwd = Ground(car.box.fwd), right = Ground(car.box.right);
        const float speed = Dot(car.vel, fwd);
        const float distance = Length(pos);
        const float boundary = gates ? 0.0f : radius;
        auto plan = Choose(i, bodies, damage, gates ? &(*gates)[i] : nullptr, boundary, d.style, decision.target);
        decision.target = plan.target;
        if (!gates && plan.target < 0)
        {
            decision.action = Action::Hold;
            control.brake = 1;
            continue;
        }
        if (!gates && secondsAfterGreen < 0.8f && distance > radius * 0.5f)
        {
            d.feint = bodies.size() == 2 && d.style > drivers_[1 - i].style;
            decision.action = Action::Charge;
            control = Pursue(Angle(fwd, right, pos * -1), speed, health.steering, false);
            continue;
        }
        // Opposite duel starts are exactly collinear. One driver peels off
        // to cross the charge while the other leads it. Seed the roles, side
        // and timing once per bout. Stop the opening after contact or near a wall.
        if (d.feint && !gates && health.damage == 0 && distance < radius * 0.9f)
        {
            const float feint = 1.3f + float((d.style >> 1) % 70) * 0.01f;
            const float pass = feint + 1.4f + float((d.style >> 8) % 90) * 0.01f;
            if (secondsAfterGreen < pass && Dot(fwd, pos) < 0.0f)
            {
                const float side = d.style & 1 ? 1.0f : -1.0f;
                const float turn = secondsAfterGreen < feint ? 0.88f : 0.0f;
                decision.action = Action::Evade;
                control = {speed < 14 ? 1.0f : 0.25f, 0, side * turn, false};
                d.cooldown = 1.0f;
                continue;
            }
        }
        d.feint = false;

        d.withoutHit = health.damage > d.lastDamage ? 0.0f : d.withoutHit + dt;
        d.lastDamage = health.damage;
        d.cooldown = std::max(0.0f, d.cooldown - dt);
        d.manoeuvre = std::max(0.0f, d.manoeuvre - dt);
        const float outward = Dot(Unit(pos), car.vel);
        const float room = boundary - distance - car.box.halfL;
        const bool atWall = boundary > 0 && room < 1.2f && Dot(fwd, pos) > 0;
        const bool brakingRoom = boundary > 0 && outward > 1 && room < 1.5f + outward * outward / 34.0f;
        if (cover && plan.target >= 0)
        {
            DirectX::XMFLOAT3 bend;
            const DirectX::XMFLOAT3 goal{pos.x + plan.to.x, car.box.base.y, pos.y + plan.to.y};
            if (cover(car.box.base, goal, car.box.halfW + 0.75f, bend)) plan.to = Ground(bend) - pos;
        }
        const float angle = Angle(fwd, right, plan.to);
        if (d.manoeuvre == 0)
        {
            decision.blocked = std::abs(speed) < 1.6f || atWall ? decision.blocked + dt : 0.0f;
            const float patience = 5.0f + float(d.style % 300) * 0.01f;
            const bool stale = !gates && d.withoutHit > patience;
            if ((atWall && speed < 4.0f) || decision.blocked > 0.85f || (stale && speed < 12.0f))
            {
                // Reverse with the opposite steering lock to swing the nose
                // into clear space. Vary consecutive attempts against a jam.
                const float escape = atWall ? Angle(fwd, right, pos * -1) : angle;
                d.turn = std::abs(escape) > 0.30f && std::abs(escape) < 2.85f ?
                         -Sign(escape) : ((d.style + d.attempts) & 1 ? 1.0f : -1.0f);
                ++d.attempts;
                d.manoeuvre = 1.15f + 0.6f * health.damage;
                d.withoutHit = decision.blocked = 0;
                decision.action = Action::Recover;
            }
            else if (!gates && plan.threat > 0 && d.cooldown == 0 && !brakingRoom && !stale)
            {
                d.manoeuvre = 0.55f;
                d.turn = plan.dodge;
                d.cooldown = 2.8f;
                decision.action = Action::Evade;
            }
            else if (stale)
            {
                // Cut the speed of a circling pair before backing out.
                decision.action = Action::Reposition;
                control = {0, 1, Sign(angle), false};
                continue;
            }
        }
        if (d.manoeuvre > 0)
        {
            if (decision.action == Action::Recover)
                control = {-1.0f, speed > 1 ? 1.0f : 0.0f, d.turn, false};
            else control = {1, 0, d.turn, false};
            continue;
        }
        decision.action = plan.target < 0 ? Action::Checkpoint : Action::Attack;
        control = Pursue(angle, speed, health.steering, false);
        // In a duel there is no advantage to losing both cars at once.
        // Leave braking room against a closing rival. A car presenting
        // its flank or driving away can still be hit at full speed.
        if (bodies.size() == 2 && !gates)
        {
            const auto& rival = bodies[1 - i];
            const V aim = Unit(Ground(rival.box.base) - pos);
            const float approaching = -Dot(aim, rival.vel);
            if (approaching > 6 && Dot(aim, fwd) > 0.45f)
            {
                const float risk = 24.f + float(d.style % 70) * 0.1f;
                const float safe = std::max(4.f, risk - approaching);
                if (speed > safe)
                {
                    control.throttle = 0;
                    control.brake = std::max(control.brake, std::min(1.f, (speed - safe) * 0.33f));
                }
            }
        }
        if (brakingRoom || atWall)
        {
            decision.action = Action::Reposition;
            control = Pursue(Angle(fwd, right, pos * -1), speed, health.steering, true);
            control.throttle = 0;
            control.brake = 1;
        }
    }
}
} // namespace destruction
