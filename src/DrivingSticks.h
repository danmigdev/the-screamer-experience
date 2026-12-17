#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

// XInput reports each stick as two signed 16-bit axes. Use the same threshold
// for either stick. Triggers and menu navigation have their own thresholds.
struct DrivingSticks
{
    struct Axis
    {
        float linear;
        float curved;
    };
    Axis leftX, leftY, rightX, rightY;

    static DrivingSticks Read(int16_t lx, int16_t ly, int16_t rx, int16_t ry, float deadzone)
    {
        const int cutoff = int(std::lround(32767.0f * std::clamp(deadzone, 0.05f, 0.60f)));
        auto read = [cutoff](int v) -> Axis {
            const int magnitude = std::min(std::abs(v), 32767);
            if (magnitude <= cutoff) return {};
            const float sign = v < 0 ? -1.0f : 1.0f;
            const float travel = float(magnitude - cutoff) / float(32767 - cutoff);
            return {sign * float(magnitude) / 32767.0f, sign * (travel * travel * 0.5f + travel * 0.5f)};
        };
        return {read(lx), read(ly), read(rx), read(ry)};
    }
};
