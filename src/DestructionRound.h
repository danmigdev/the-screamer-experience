#pragma once

#include "DestructionDamage.h"

#include <algorithm>
#include <cmath>

// Result and spectator state are derived only after the entire collision tick.
// A car with zero velocity still counts. The player can watch the field finish.
class DestructionRound
{
public:
    static constexpr int kLive = -2, kDraw = -1;
    static constexpr unsigned kStartTicks = 3 * 120;

    // Match ClassicDriving's neutral throttle response while the grid stays fixed.
    void RevOnGrid(float throttle, float dt)
    {
        if (!Held()) return;
        const float target = std::clamp(throttle, 0.0f, 1.0f);
        gridRpm_ = target + (gridRpm_ - target) * std::pow(0.875f, 50.0f * dt);
    }

    float Rpm(float rolling) const
    {
        if (Held()) return gridRpm_;
        // As first gear engages, let the tachometer and sound settle towards
        // road speed instead of cutting straight from redline to idle.
        if (ElapsedTicks() >= 60) return rolling;
        return std::max(rolling, gridRpm_ * (1.0f - float(ElapsedTicks()) / 60.0f));
    }

    void Tick(const DestructionDamage& damage, size_t count)
    {
        if (result_ != kLive) return;
        ++tick_;
        if (damage.Running() <= 1) result_ = damage.SoleSurvivor();
        if (damage.Running() && damage.Get(focus_).disabled) Next(damage, count);
    }

    void Next(const DestructionDamage& damage, size_t count)
    {
        if (!damage.Get(0).disabled) return;
        for (size_t i = 1; i < count; ++i)
        {
            const size_t other = (focus_ + i) % count;
            if (!damage.Get(other).disabled)
            {
                focus_ = other;
                break;
            }
        }
    }

    // Circuit drivers remain classified after finishing. Neither a sole
    // survivor nor a disabled player ends the race for the rest of the field.
    void RaceTick(bool complete, int winner, size_t focus)
    {
        if (Over()) return;
        ++tick_;
        focus_ = focus;
        if (complete) result_ = winner;
    }
    void Watch(size_t slot) { if (!Over()) focus_ = slot; }
    void Resolve(int result) { if (!Over()) result_ = result; }
    unsigned ElapsedTicks() const { return Held() ? 0 : tick_ - kStartTicks; }

    bool Held() const { return tick_ < kStartTicks; }
    double Clock() const { return (double(tick_) - kStartTicks) / 120.0; }
    bool Over() const { return result_ != kLive; }
    int Result() const { return result_; }
    size_t Focus() const { return focus_; }

private:
    float gridRpm_ = 0.0f;
    unsigned tick_ = 0;
    int result_ = kLive;
    size_t focus_ = 0;
};
