#pragma once

#include "Contacts.h"

#include <cstddef>
#include <vector>

struct CarBody;

// Mechanical damage belongs to one Destruction match. Slot numbers identify
// drivers, even when several of them use the same car model.
class DestructionDamage
{
public:
    enum class Region { Front, Side, Rear };
    enum class Cause { Impact, WallPush, Chain, Unassisted };
    struct State
    {
        float damage = 0.0f; // 0..1, persistent until Reset
        float steering = 1.0f, drive = 1.0f; // multipliers for controls
        bool disabled = false;
        uint32_t knockouts = 0;
    };
    struct Knockout
    {
        uint64_t step;
        uint32_t victim;
        int driver; // -1 for an unassisted failure
        Cause cause;
        Region region;
    };

    void Reset(size_t cars);
    // Call once per simulation tick, even with no contacts. Supply poses and
    // velocities before the impulse solver, and this tick's contacts from first.
    void Step(float dt, const std::vector<CarBody>& before, const std::vector<ContactEvent>& contacts,
              size_t first = 0);

    const State& Get(size_t slot) const { return cars_[slot]; }
    size_t Running() const { return cars_.size() - knockouts_.size(); }
    int SoleSurvivor() const; // -1 if zero or multiple cars are still running
    const std::vector<Knockout>& Knockouts() const { return knockouts_; }
    // Only onset hits in the last step, one event per participant for visual damage.
    const std::vector<ContactEvent>& Impacts() const { return impacts_; }

private:
    struct Push
    {
        int driver = -1;
        DirectX::XMFLOAT3 direction = {};
        double expires = 0.0;
    };
    double time_ = 0.0;
    uint64_t step_ = 0;
    std::vector<State> cars_;
    std::vector<Push> pushes_;
    std::vector<double> lastTouch_;
    std::vector<Knockout> knockouts_;
    std::vector<ContactEvent> impacts_;
};
