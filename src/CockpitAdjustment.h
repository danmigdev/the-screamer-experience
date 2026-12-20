#pragma once

#include <algorithm>
#include <array>

// Signed steps about the generated eye and mirror aims. Positive means up,
// forward or to the right in the reflected picture. No lateral seat control.
struct CockpitAdjustment
{
    enum Axis { Height, Reach, CentreX, CentreY, LeftX, LeftY, RightX, RightY, Count };
    enum Mirror { Centre = 1, Left = 2, Right = 4 };
    static constexpr int limit = 10;
    std::array<int, Count> steps = {};

    void Nudge(Axis axis, int direction)
    {
        steps[axis] = std::clamp(steps[axis] + direction, -limit, limit);
    }

    float Travel(Axis axis, float negative, float positive) const
    {
        return float(steps[axis]) / limit * std::max(0.0f, steps[axis] < 0 ? negative : positive);
    }
};
