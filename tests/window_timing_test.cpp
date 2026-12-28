#include "WindowTiming.h"
#include "FrameStalls.h"
#include "GpuTimings.h"
#include "TraceBuffer.h"

#include <cassert>
#include <climits>
#include <cstdio>

int main()
{
    GpuTimings gpu;
    assert(!gpu.Pending());
    // Counter values can exceed the exact integer range of double. Subtract first.
    constexpr UINT64 tick = UINT64(1) << 60;
    UINT64 stamps[GpuTimings::Count] = {tick, tick + 10, tick + 10, tick + 15, tick + 17, tick + 25};
    GpuTimings::Durations msGpu;
    assert(GpuTimings::Decode(stamps, 2000, msGpu));
    const GpuTimings::Durations expectedGpu{5, 0, 2.5, 1, 4};
    assert(msGpu == expectedGpu);
    assert(!GpuTimings::Decode(stamps, 0, msGpu));
    stamps[GpuTimings::Post] = tick + 9;
    assert(!GpuTimings::Decode(stamps, 2000, msGpu));
    UINT64 empty[GpuTimings::Count] = {};
    assert(!GpuTimings::Decode(empty, 2000, msGpu));

    // The device can outlive a session and other queue signals can consume IDs.
    // A real wait needs a matching older signal on the same slot.
    static_assert(GpuTimings::kFrames == 4 && GpuTimings::kCountdownFrames >= 105);
    using Submission = GpuTimings::Submission;
    std::array<Submission, GpuTimings::kCountdownFrames> rows{};
    for (UINT i = 0; i < rows.size(); ++i)
    {
        const uint64_t target = i < 2 ? 0 : rows[i - 2].signal;
        rows[i] = {i, 350 + i, i % 2, target, target, tick + 3 * i};
    }
    assert(!rows[0].Waited() && rows[0].WaitSource(rows.data(), 0) == -1);
    auto& late = rows[104];
    assert(late.Interval(104) == 0 && late.Interval(105) == 105);
    assert(late.deviceFrame == 454 && !late.Waited() && late.WaitSource(rows.data(), 104) == -1);
    --late.completed;
    assert(late.Waited() && late.WaitSource(rows.data(), 104) == 102);
    late.target = rows[103].signal; // a different slot
    assert(late.WaitSource(rows.data(), 104) == -1);
    late.target = rows[104].signal; // the current row must never match itself
    assert(late.WaitSource(rows.data(), 104) == -1);
    const Submission priorSession{0, 350, 0, 78, 70, 81};
    assert(priorSession.Waited() && priorSession.WaitSource(rows.data(), 0) == -1);
    assert(rows.back().Interval(rows.size() - 1) == 0);
    assert(rows.back().Interval(rows.size() + 1) == rows.size());

    constexpr size_t limit = 64 * 1024 * 1024;
    static_assert(TraceBufferBytes(0, 7, 16) == 0);
    static_assert(TraceBufferBytes(-1, 7, 16) == 0);
    static_assert(TraceBufferBytes(1, 7, 16) == 56);
    static_assert(TraceBufferBytes(7800, 12, 4096) == 12 + 7802 * 4096);
    static_assert(TraceBufferBytes(1, limit - 48, 16) == limit);
    static_assert(TraceBufferBytes(1, limit - 47, 16) == 0);
    static_assert(TraceBufferBytes(INT_MAX, 12, 4096) == 0);
    static_assert(TraceBufferBytes(2, 1, size_t(-1)) == 0);
    static_assert(TraceBufferBytes(1, size_t(-1), 0) == 0);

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
    stalls.ends = {9420, 9421, 9422, 9422, 9423, 9427, 9430, 9431, 10431, 10432, 0};
    stalls.Tick(19, 1.015, 10435, 1000);
    assert(stalls.samples.size() == 1 && stalls.samples[0].frame == 19);
    const std::array<double, FrameStalls::Count> expected{0, 1, 1, 0, 1, 4, 3, 1, 1000, 1, 3};
    assert(stalls.samples[0].ms == expected);
    // A long scene update has a different signature from a presentation stall.
    stalls.SceneDelta({100, 200, 300}, {103, 205, 380});
    stalls.ends = {10436, 10527, 10528, 10529, 10530, 10531, 10532, 10533, 10534, 10535, 0};
    stalls.Tick(20, 0.110, 10545, 1000);
    assert(stalls.samples.size() == 2);
    assert(stalls.samples.back().physicsMs == 3 && stalls.samples.back().measureMs == 5 &&
           stalls.samples.back().writeMs == 80);
    const auto& ms = stalls.samples.back().ms;
    assert(ms[FrameStalls::Scene] == 91 && ms[FrameStalls::Fence] == 1 && ms[FrameStalls::Events] == 10);
    double sum = 0;
    for (double t : ms) sum += t;
    assert(sum == 110);
    // Never attribute trace work from an earlier interval to a later stall.
    stalls.SceneDelta({103, 205, 380}, {104, 207, 380});
    stalls.Tick(21, 0.015, 10560, 1000);
    stalls.ends.fill(10560);
    stalls.Tick(22, 0.130, 10690, 1000);
    assert(stalls.samples.size() == 3 && stalls.samples.back().physicsMs == 0 &&
           stalls.samples.back().measureMs == 0 && stalls.samples.back().writeMs == 0);
    std::puts("Window timing tests passed");
}
