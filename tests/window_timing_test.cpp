#include "WindowTiming.h"
#include "FrameStalls.h"

#include <cassert>
#include <cstdio>

int main()
{
    WindowTiming window;
    assert(!window.Minimized());
    assert(window.Elapsed(0, 16, 1000) == 0.016);
    window.OnSize(false); // an ordinary resize still counts
    assert(window.Elapsed(16, 516, 1000) == 0.5);

    window.OnSize(true);
    window.OnSize(true);
    assert(window.Minimized());
    window.OnSize(false);
    window.OnSize(false);
    assert(!window.Minimized());
    double raceTime = 1.0;
    raceTime += window.Elapsed(516, 65000, 1000);
    assert(raceTime == 1.0);
    raceTime += window.Elapsed(65000, 65020, 1000);
    assert(raceTime == 1.02);

    window.OnSize(true);
    window.OnSize(false);
    assert(window.Elapsed(65020, 65024, 1000) == 0.0);
    assert(window.Elapsed(65024, 65034, 1000) == 0.01);
    // Loading, a restore and an exact 100 ms interval are not long frames.
    FrameStalls stalls;
    stalls.Tick(0, 3.0, 3000, 1000);
    stalls.Tick(1, 0.0, 9000, 1000);
    stalls.Tick(2, 0.1, 9100, 1000);
    for (size_t i = 1; i <= 16; ++i) stalls.Tick(2 + i, 0.02, 9100 + 20 * i, 1000);
    assert(stalls.samples.empty());
    // A later stall must survive even after the first twelve hitches.
    stalls.ends = {9422, 9423, 9427, 9430, 9431, 10431, 10432, 0};
    stalls.Tick(19, 1.015, 10435, 1000);
    assert(stalls.samples.size() == 1 && stalls.samples[0].frame == 19);
    const std::array<double, FrameStalls::Count> expected{2, 1, 4, 3, 1, 1000, 1, 3};
    assert(stalls.samples[0].ms == expected);
    std::puts("Window timing tests passed");
}
