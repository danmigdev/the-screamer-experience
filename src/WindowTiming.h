#pragma once

#include <cstdint>

// A minimize and its restore can arrive in the same message pump. Remember
// the suspension until the first frame after the swap chain is ready again.
class WindowTiming
{
public:
    void OnSize(bool minimized)
    {
        minimized_ = minimized;
        if (minimized) restart_ = true;
    }

    bool Minimized() const { return minimized_; }

    double Elapsed(int64_t previous, int64_t now, int64_t frequency)
    {
        if (!restart_) return double(now - previous) / double(frequency);
        restart_ = false;
        return 0.0;
    }

private:
    bool minimized_ = false;
    bool restart_ = false;
};
