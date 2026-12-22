#include "LoadingProgress.h"

#include <cstdio>

int main()
{
    using Step = LoadingProgress::Step;
    int failed = 0;
    auto check = [&](bool ok, const char* message) {
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", message);
        if (!ok) ++failed;
    };

    LoadingProgress bar;
    bar.Advance(100.0f);
    check(bar.fill == 0, "time alone completes no work");
    bar.Completed(Step::Handoff);
    bar.Advance(1.0f / 60);
    check(bar.fill > 0 && bar.fill < bar.target, "the first completed stage eases in");
    const float previous = bar.fill;
    bar.Advance(-1.0f);
    check(previous == bar.fill, "a clock adjustment cannot reverse the fill");
    bool bounded = true, animated = true;
    for (Step step : {Step::Scene, Step::Grid, Step::Art, Step::Lighting, Step::Effects, Step::Renderer, Step::Overlay})
    {
        const float previousTarget = bar.target;
        bar.Completed(step);
        check(bar.target > previousTarget, "finishing each loading stage advances the target");
        const float target = bar.target;
        bar.Completed(Step::Handoff);
        for (int i = 0; i < 600; ++i)
        {
            const float before = bar.fill, glow = bar.phase;
            bar.Advance(1.0f / 60);
            bounded &= bar.fill >= before && bar.fill <= target && bar.target == target && bar.fill < 1;
            animated &= bar.phase != glow && bar.phase >= 0 && bar.phase < 1;
        }
    }
    check(bounded, "long and skipped stages never overstate or undo completed work");
    check(animated, "activity continues while a stage is waiting");
    bar.Completed(Step::Ready);
    check(bar.fill == 1, "ready completes immediately");
    bar = {};
    check(bar.target == 0 && bar.phase == 0 && bar.fill == 0, "a retry has no stale progress");

    bool fits = true;
    for (int width : {320, 640, 1280, 1920, 3440})
        for (int height : {240, 400, 1080, 1440})
            for (bool menu : {true, false})
            {
                const auto r = LoadingProgress::Bounds(width, height, menu);
                fits &= r.left >= 0 && r.left < r.right && r.right <= width;
                fits &= r.top >= 0 && r.top < r.bottom && r.bottom <= height;
                fits &= r.left + r.right == width;
            }
    check(fits, "both bars stay centred on narrow and wide displays");
    const auto menu = LoadingProgress::Bounds(1600, 1080, true);
    check(menu.right - menu.left == 520 && menu.top == 593, "matches the selector's empty track");
    return failed ? 1 : 0;
}
