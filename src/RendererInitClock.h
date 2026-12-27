#pragma once

#include <chrono>

// Each lap measures wall time on one initialization path. Keep the ray
// task's clock independent of the calling thread, which can run in parallel.
class RendererInitClock
{
    using Clock = std::chrono::steady_clock;

public:
    explicit RendererInitClock(bool enabled) : enabled_(enabled)
    {
        if (enabled_) last_ = Clock::now();
    }

    double Lap()
    {
        if (!enabled_) return 0.0;
        const auto now = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(now - last_).count();
        last_ = now;
        return ms;
    }

private:
    bool enabled_;
    Clock::time_point last_;
};
