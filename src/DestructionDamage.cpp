#include "DestructionDamage.h"
#include "CarCollision.h"

#include <algorithm>
#include <cmath>
#include <map>
#include <tuple>

namespace
{
using DirectX::XMFLOAT3;
using Region = DestructionDamage::Region;
constexpr uint32_t kWall = UINT32_MAX;
constexpr float kMechanicalScale = (1.0f / 3.0f) * 0.34f; // Keep 34% of the previous loss without changing impulses or breakage.
constexpr double kSeparation = 0.30; // seconds without contact before a new hit
constexpr double kAssist = 1.50;     // seconds from the original shove, even through a chain

float Dot(const XMFLOAT3& a, const XMFLOAT3& b)
{
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

XMFLOAT3 Negate(const XMFLOAT3& v) { return {-v.x, -v.y, -v.z}; }

ContactEvent Reverse(ContactEvent e)
{
    std::swap(e.carA, e.carB);
    e.normal = Negate(e.normal);
    return e;
}

// Keep the strongest contact geometry once, but retain each body's own
// speed change for visual damage. A wall has no second participant.
struct Pair
{
    ContactEvent hit;
    float impulse[2] = {};
};

using PairKey = std::pair<uint32_t, uint32_t>;
std::map<PairKey, Pair> Collect(const std::vector<ContactEvent>& contacts, size_t first, size_t count)
{
    std::map<PairKey, Pair> pairs;
    for (size_t i = first; i < contacts.size(); ++i)
    {
        ContactEvent e = contacts[i];
        if (e.carA >= count || (e.carB != kWall && e.carB >= count) || e.carA == e.carB ||
            e.type > 2 || !std::isfinite(e.relSpeed) || e.relSpeed < 0.0f) continue;
        const bool reversed = e.carA > e.carB;
        if (reversed) e = Reverse(e);
        auto [it, inserted] = pairs.try_emplace({e.carA, e.carB});
        auto& pair = it->second;
        auto& impulse = pair.impulse[reversed ? 1 : 0];
        impulse = std::max(impulse, e.impulse);
        const auto rank = [](const ContactEvent& h) {
            return std::make_tuple(h.type != 2, h.relSpeed, h.position.x, h.position.y, h.position.z,
                                   h.normal.x, h.normal.y, h.normal.z);
        };
        if (inserted || rank(e) > rank(pair.hit)) pair.hit = e;
    }
    return pairs;
}

Region Struck(const CollisionWorld::Box& box, const ContactEvent& e)
{
    const XMFLOAT3 d{e.position.x - box.base.x, e.position.y - box.base.y, e.position.z - box.base.z};
    float x = Dot(d, box.right), z = Dot(d, box.fwd);
    // At a deep overlap the contact can lie near the centre of the car.
    // In that case classify the face from which the impulse arrived.
    if (std::abs(x) < 0.25f * box.halfW && std::abs(z) < 0.25f * box.halfL)
    {
        x = -Dot(e.normal, box.right) * box.halfW;
        z = -Dot(e.normal, box.fwd) * box.halfL;
    }
    if (std::abs(x) * box.halfL > std::abs(z) * box.halfW) return Region::Side;
    return z < 0.0f ? Region::Rear : Region::Front;
}

XMFLOAT3 Velocity(const CarBody& b, const XMFLOAT3& at)
{
    return {b.vel.x + b.yawRate * (at.z - b.box.base.z), 0.0f,
            b.vel.y - b.yawRate * (at.x - b.box.base.x)};
}

struct Blow
{
    float loss, approach, incoming;
    Region region;
};

Blow Measure(const ContactEvent& e, const std::vector<CarBody>& frame)
{
    const auto& car = frame[e.carA];
    const auto a = Velocity(car, e.position);
    const auto b = e.carB == kWall ? XMFLOAT3{} : Velocity(frame[e.carB], e.position);
    const float slide = (a.x - b.x) * e.normal.z - (a.z - b.z) * e.normal.x;
    const float speed = e.relSpeed;
    const float direct = speed / std::hypot(speed, slide);
    const Region region = Struck(car.box, e);
    // A reinforced nose tolerates ramming better than the doors. The
    // linear term keeps repeated, separated low-speed blows meaningful.
    const float exposure = region == Region::Front ? 0.82f : region == Region::Rear ? 1.05f : 1.20f;
    const float loss = exposure * speed * (0.003f + 0.0007f * speed) * (0.45f + 0.55f * direct);
    return {loss * kMechanicalScale, -Dot(a, e.normal), Dot(b, e.normal), region};
}
} // namespace

void DestructionDamage::Reset(size_t cars)
{
    time_ = 0.0;
    step_ = 0;
    cars_.assign(cars, State{});
    pushes_.assign(cars, Push{});
    lastTouch_.assign(cars * (cars + 1), -1.0);
    knockouts_.clear();
    impacts_.clear();
}

int DestructionDamage::SoleSurvivor() const
{
    if (Running() == 1)
        for (size_t i = 0; i < cars_.size(); ++i)
            if (!cars_[i].disabled) return int(i);
    return -1;
}

void DestructionDamage::Step(float dt, const std::vector<CarBody>& before,
                             const std::vector<ContactEvent>& contacts, size_t first)
{
    impacts_.clear();
    const size_t n = cars_.size();
    if (!(dt > 0) || !std::isfinite(dt) || before.size() != n) return;
    time_ += dt;
    ++step_;
    if (first >= contacts.size()) return;

    for (const auto& entry : Collect(contacts, first, n))
    {
        const auto& pair = entry.second;
        auto e = pair.hit;
        const bool wall = e.carB == kWall;
        auto& last = lastTouch_[size_t(e.carA) * (n + 1) + (wall ? n : e.carB)];
        const bool held = time_ - last <= kSeparation;
        const bool impact = e.type != 2 && e.relSpeed > 0.0f;
        if (held || impact) last = time_;
        if (held || !impact) continue;
        e.impulse = pair.impulse[0];
        if (!wall && !e.impulse) e.impulse = pair.impulse[1] * before[e.carB].mass / before[e.carA].mass;
        impacts_.push_back(e);
        if (!wall)
        {
            auto other = Reverse(e);
            other.impulse = pair.impulse[1] ? pair.impulse[1] : e.impulse * before[e.carA].mass / before[e.carB].mass;
            impacts_.push_back(other);
        }
    }
    if (impacts_.empty()) return;

    // Find the dominant shove on each car before resolving any wall or
    // secondary impact. A mutual head-on hit gives neither car a push claim.
    std::vector<Blow> blows;
    blows.reserve(impacts_.size());
    std::vector<float> force(n);
    for (const auto& e : impacts_)
    {
        const auto hit = Measure(e, before);
        blows.push_back(hit);
        if (e.carB != kWall && !cars_[e.carB].disabled && hit.incoming > 1.5f * hit.approach &&
            hit.incoming > 0.0f && e.relSpeed >= 5.0f && e.relSpeed > force[e.carA])
        {
            force[e.carA] = e.relSpeed;
            pushes_[e.carA] = {int(e.carB), e.normal, time_ + kAssist};
        }
    }
    const auto pushed = [&](uint32_t slot, const XMFLOAT3& direction) {
        const auto& push = pushes_[slot];
        return push.driver >= 0 && push.expires >= time_ && Dot(push.direction, direction) > 0.5f;
    };

    // Carry the original driver's credit down aligned shoves without
    // extending the window. Resolve from the same snapshot in every slot.
    auto resolved = pushes_;
    for (size_t i = 0; i < n; ++i)
    {
        if (!force[i]) continue;
        auto& push = resolved[i];
        for (size_t depth = 1; depth < n; ++depth)
        {
            const auto source = uint32_t(push.driver);
            if (!pushed(source, push.direction) || pushes_[source].driver == int(i)) break;
            push.driver = pushes_[source].driver;
            push.expires = pushes_[source].expires;
            if (!force[source]) break;
        }
    }
    pushes_.swap(resolved);

    // Accumulate the whole batch. If several hits finish the same car,
    // credit its largest loss, with the canonical pair order breaking ties.
    std::vector<Knockout> cause(n);
    std::vector<float> largest(n);
    for (size_t i = 0; i < impacts_.size(); ++i)
    {
        const auto& e = impacts_[i];
        const auto& hit = blows[i];
        const auto victim = e.carA, other = e.carB;
        auto& car = cars_[victim];
        if (car.disabled) continue;
        car.damage += hit.loss;
        car.steering -= hit.loss * (hit.region == Region::Front ? 0.72f : 0.34f);
        car.drive -= hit.loss * (hit.region == Region::Rear ? 0.80f : 0.45f);
        if (hit.loss <= largest[victim]) continue;
        largest[victim] = hit.loss;
        auto& credit = cause[victim];
        credit = {step_, victim, -1, Cause::Unassisted, hit.region};
        if (other != kWall && pushed(other, e.normal) && pushes_[other].driver != int(victim))
        {
            credit.driver = pushes_[other].driver;
            credit.cause = Cause::Chain;
        }
        else if (other != kWall && !cars_[other].disabled && hit.incoming > 0.0f &&
                 hit.incoming >= 0.5f * hit.approach)
        {
            credit.driver = int(other);
            credit.cause = Cause::Impact;
        }
        else if (pushed(victim, Negate(e.normal)))
        {
            credit.driver = pushes_[victim].driver;
            credit.cause = other == kWall ? Cause::WallPush : Cause::Chain;
        }
    }
    for (size_t i = 0; i < n; ++i)
    {
        auto& car = cars_[i];
        if (car.disabled || car.damage < 1.0f) continue;
        car.disabled = true;
        car.damage = 1.0f;
        car.steering = car.drive = 0.0f;
        knockouts_.push_back(cause[i]);
        if (cause[i].driver >= 0) ++cars_[cause[i].driver].knockouts;
    }
}
