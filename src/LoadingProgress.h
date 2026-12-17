#pragma once

#include <algorithm>
#include <cmath>

// The solid fill follows completed work. The separate moving glint means
// that a job is still running, even if its duration cannot be predicted.
struct LoadingProgress
{
    enum class Step { Handoff = 4, Scene = 32, Grid = 42, Art = 48, Lighting = 58, Renderer = 81,
                      Overlay = 92, Effects = 97, Ready = 100 };

    float fill = 0.0f;
    float target = 0.0f;
    float phase = 0.0f;

    void Completed(Step step)
    {
        target = std::max(target, float(step) / 100.0f);
        if (step == Step::Ready) fill = 1.0f;
    }

    void Advance(float seconds)
    {
        const float dt = std::clamp(seconds, 0.0f, 0.1f);
        fill = std::min(target, fill + (target - fill) * (1.0f - std::exp(-6.0f * dt)));
        phase = std::fmod(phase + dt * 0.85f, 1.0f);
    }

    struct Bar { int left, top, right, bottom; };
    static Bar Bounds(int width, int height, bool selector)
    {
        const float scale = std::min(float(height) / 1080.0f, float(width) / 1600.0f);
        const int half = std::max(1, int(std::round(260 * scale)));
        const int y = int(std::round(selector ? height * 0.46f + 96 * scale : height * 0.94f));
        return {std::max(0, width / 2 - half), y, std::min(width, width / 2 + half),
                std::min(height, y + std::max(2, int(std::round(6 * scale))))};
    }
};
