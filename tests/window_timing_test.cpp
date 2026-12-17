#include "WindowTiming.h"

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
    std::puts("Window timing tests passed");
}
