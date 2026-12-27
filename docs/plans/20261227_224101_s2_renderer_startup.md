# Measure renderer startup phases (#400)

## Goal and observation

The previous hidden, silent 245-frame control reached first present in 36.325 to
55.341 seconds under different host loads. About 82% elapsed between the post
settings message and the vegetation report. These log boundaries include both
`Renderer::CreatePipelines` and `Renderer::InitVegetation`. The latter also
creates pipelines before preparing geometry and texture data. Console timing
cannot separate them.

## Design

Measure elapsed wall time at phase boundaries only under `--verbose` or
`--frame-log`. Include separate graphics and vegetation pipeline measurements.
Measure the two asynchronous scene ray-tracing pipelines on their own task.
Keep the caller's wait separate because the work can overlap raster and glass
pipeline creation. Do not change scheduling, caching, render settings, the
frame CSV, physics or replay traces. Omit clock reads and additional logging
on the ordinary path.

## Verification

Build the opt-in release using the local SDK. Repeat the previous private
245-frame control with isolated profiles, no audio, no media capture and no
external counter polling. Check phase accounting, the previous physics trace,
installation inputs and the engine log. Keep the 100 ms interval and 45 s
reference cold-start targets. The development host has uncontrolled load and
cache state. This is diagnostic work for #400. The full #362 and #378 paths,
selection response, cancellation, focus, motion and reference hardware
acceptance remain open.

## Reading the diagnostics

The `[renderer-init]` lines use milliseconds from a monotonic wall clock.
The `wall` row covers entry to `Renderer::Init` through the final upload buffer
mapping. Add its seven phase values once. The `pipeline caller` and `vegetation`
rows break down the two matching phases. They omit the cost of emitting their
own summaries and the surrounding call overhead. The vegetation row appears
only when vegetation data is available. The ray task row appears only when
inline ray tracing is supported. A skipped branch can have a near-zero
interval from the two boundary reads.

The pipeline caller measures task dispatch, three raster variants, glass,
sky, the wait for the ray task, blit and post-processing separately. The
ray task reports its own two variants after the caller joins it. Its times
must not be added to the caller's total. The measurements include driver
calls, CPU scheduling and waits. GPU execution time and driver cache hits
cannot be inferred from these numbers.

## Results

On Windows, `build.bat release s2setup` with `BUILD_NAME=optin` and the existing
local SDK passed on fb3ee44 plus these diagnostics. Executable SHA-256
`35dfcfbc0532086096e2fc660ffa1ab5037b56afd387f0fb40f42978aaa251d0`.
The original CPU installation selection, receipt, content index and pack
retained their digests and timestamps after each run. Both runs used the same
first installed layout, roster and model as the earlier five controls, one
local autopilot, zero opponents, isolated profiles, hidden window, no music
or audio, Low effects, VSync off and DLSS Quality. The GeForce RTX 4070 with
driver 32.0.16.2147 rendered 853 by 480 for 1280 by 720 output.

| Elapsed time in ms unless specified | First | Repeat |
|---|---:|---:|
| Host CPU busy across process lifetime | 72.47% | 64.18% |
| Session start to first present | 44134.856 | 40267.562 |
| Renderer initialization | 36550.392 | 33367.041 |
| Pipeline creation | 31255.562 | 28278.259 |
| First ray scene pipeline, overlapping | 31127.571 | 28170.718 |
| Second ray winding, overlapping | 0.262 | 0.269 |
| Caller creating first raster scene pipeline | 4300.516 | 4339.980 |
| Caller creating ray glass pipeline | 5869.383 | 4483.401 |
| Caller waiting on ray scene task | 19829.163 | 18214.844 |
| Vegetation setup | 4768.540 | 4649.979 |
| Vegetation pipelines | 673.678 | 682.599 |
| Vegetation geometry and layers | 3788.869 | 3677.511 |
| Vegetation impostors including mip chains | 276.328 | 261.381 |
| Frame interval p99 | 27.795 | 27.590 |
| Frame interval maximum | 32.472 | 32.833 |

Pipeline setup accounted for 70.82% and 70.23% of time to first present.
The first inline ray scene pipeline (`scenePsoCullRT_`) occupied almost all
of that phase. Its remaining wait alone took 19.829 and 18.215 seconds after
the caller's other work. Prioritize that pipeline for investigation. These
results do not identify the internal driver cost or predict time saved by
changing any one operation.

The existing first-present checker accepted both pairs with cache state
unknown. Each run recorded 245 frames, 244 intervals, zero intervals over
100 ms and no engine errors. Both physics traces matched all five previous
controls byte for byte by digest. A private accounting check verified all four
rows, reconciled the seven wall phases to within 0.005 ms of their total and
checked that nested intervals fit their enclosing phase after rounding.
The two cold-start reference comparisons remain unverified.

A private synthetic C++ check covered disabled timing and consecutive laps.
From `tools/`, `python -B -m unittest test_s1_pacing test_no_local_paths`
passed all five checks. The runs used frame logging. The verbose-only and
ordinary launch paths were reviewed in code without additional GPU runs.
