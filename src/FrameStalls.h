#pragma once

#include "Common.h"

#include <array>

// Cumulative QPC ticks within the scene. The trace has two distinct costs, the
// geometry measurements and a synchronous write to the requested file.
struct SceneCounters
{
    int64_t physics = 0, measure = 0, write = 0;
};

// A frame-log row runs from one sample of the session clock to the next.
// These are wall times on the main thread. They include descheduling and
// driver waits, and do not measure the duration of a GPU dispatch.
struct FrameStalls
{
    enum Phase { Controls, Scene, CameraAudio, Overlay, Acquire, Fence, Record, Submit, Present, Finish, Events, Count };
    struct Sample
    {
        size_t frame;
        std::array<double, Count> ms;
        double threadMs; // coarse OS accounting, includes both user and kernel execution
        double physicsMs = 0.0, measureMs = 0.0, writeMs = 0.0;
    };

    std::vector<Sample> samples;

    // At BeginFrame, before the next signal overwrites this slot's target.
    bool captureFence = false;
    uint64_t deviceFrame = 0, target = 0, completed = 0;
    UINT slot = 0;

    void SceneDelta(const SceneCounters& before, const SceneCounters& after)
    {
        scene = {after.physics - before.physics, after.measure - before.measure, after.write - before.write};
    }

    void Mark(Phase phase)
    {
        LARGE_INTEGER now;
        QueryPerformanceCounter(&now);
        ends[phase] = now.QuadPart;
    }

    // Use the elapsed time reported by WindowTiming, so a restore never
    // turns a suspended window into a stall. Frame zero is scene startup.
    void Tick(size_t frame, double elapsed, int64_t now, int64_t frequency)
    {
        FILETIME created{}, exited{}, kernel{}, user{};
        const auto ticks = [](FILETIME t) { return (uint64_t(t.dwHighDateTime) << 32) | t.dwLowDateTime; };
        const bool valid = GetThreadTimes(GetCurrentThread(), &created, &exited, &kernel, &user) != FALSE;
        const uint64_t cpu = ticks(kernel) + ticks(user);
        if (frame && elapsed > 0.100)
        {
            ends[Events] = now;
            Sample s{frame, {}, valid && lastValid ? double(cpu - lastCpu) / 10000.0 : -1.0};
            const double scale = 1000.0 / double(frequency);
            s.physicsMs = double(scene.physics) * scale;
            s.measureMs = double(scene.measure) * scale;
            s.writeMs = double(scene.write) * scale;
            int64_t previous = start;
            for (size_t i = 0; i < Count; ++i)
            {
                s.ms[i] = double(ends[i] - previous) * 1000.0 / double(frequency);
                previous = ends[i];
            }
            samples.push_back(s);
        }
        scene = {};
        lastCpu = cpu;
        lastValid = valid;
        start = now;
    }

    int64_t start = 0;
    uint64_t lastCpu = 0;
    bool lastValid = false;
    SceneCounters scene;
    std::array<int64_t, Count> ends{};
};
