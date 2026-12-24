#pragma once

#include "Common.h"

#include <array>

// A frame-log row runs from one sample of the session clock to the next.
// These are wall times on the main thread. They include descheduling and
// driver waits, and do not measure the duration of a GPU dispatch.
struct FrameStalls
{
    enum Phase { Update, Acquire, Fence, Record, Submit, Present, Finish, Events, Count };
    struct Sample
    {
        size_t frame;
        std::array<double, Count> ms;
    };

    std::vector<Sample> samples;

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
        if (frame && elapsed > 0.100)
        {
            ends[Events] = now;
            Sample s{frame, {}};
            int64_t previous = start;
            for (size_t i = 0; i < Count; ++i)
            {
                s.ms[i] = double(ends[i] - previous) * 1000.0 / double(frequency);
                previous = ends[i];
            }
            samples.push_back(s);
        }
        start = now;
    }

    int64_t start = 0;
    std::array<int64_t, Count> ends{};
};
