# Overlap independent renderer initialization with the scene ray task (#400)

## Goal and observation

The [startup diagnostics](20261227_224101_s2_renderer_startup.md) found the caller
waiting 19.829 and 18.215 seconds for the two scene ray pipelines. About five
seconds of remaining renderer initialization did not use either pipeline.
Only `Renderer::RecordFrame` reads these states. Test whether the caller can
prepare the remaining resources while the same ray task is in flight.

## Design and safety

Build a separate candidate on fb3ee44 with the timing patch. Keep the existing
task launch policy. Give the immutable vertex input layout static lifetime.
Return the two pipeline objects and their timings from the task. Collect them
together before `Renderer::Init` completes. Preserve the first frame's settings
and ray path. If caller setup fails, its local future waits for any running task
during unwinding. If the task fails, propagate the failure before rendering.

Retain the same timing labels. The caller pipeline time consists of its initial
setup and the final wait. Account for the intervening work in its own phases.
Do not add the concurrent worker's duration to the caller time.

## Verification

Use the local SDK for an opt-in release. Compare the frozen timing build with
this candidate in interleaved pairs using the same installed CPU selection,
hidden and silent 245-frame control and isolated settings. No cache changes,
recording, external process polling or uploads. Reconcile stage times, previous
trace digests, frame intervals, install inputs and load. Keep the 100 ms and
45 s reference targets. Host load, cache state, UI response, memory and
reference hardware remain separate acceptance work.

## Implementation and checks

The worker holds its own device and root signature references. It captures the
pipeline descriptor by value. Its input layout and shader bytecode remain valid
after `CreatePipelines` returns. The caller collects both states after the
last upload buffer mapping. The `ray-wait` lap now covers that final join and
publication. The `pipelines` wall value adds that lap to the initial synchronous
setup. The nested caller and worker summaries print after the join.

Both opt-in releases used `build.bat release s2setup` with `BUILD_NAME=optin`.
The SHA-256 values were

- A, timing build, `35dfcfbc0532086096e2fc660ffa1ab5037b56afd387f0fb40f42978aaa251d0`
- B, overlapped build, `cfb49b5746d68d57026dfd7a33dd2ea43257b93cc8dc271b634153fae250b819`

A private synthetic C++ harness used the result structure and publication
block with mock objects. It covered success, failure on either winding, caller
failure before joining, and no ray task, under both async and deferred policies.
All ten checks passed. The harness did not simulate a real device failure.
The five pacing and path checks passed with
`python -B -m unittest test_s1_pacing test_no_local_paths` from `tools/`.

## A/B results

The same hidden, silent control used the CPU installation and first selection
from the timing experiment. One autopilot, no opponents, Low effects, VSync off,
DLSS Quality at 853 by 480 for 1280 by 720 output, GeForce RTX 4070, driver
32.0.16.2147. The concurrent builds finished before the first A run. Times are
milliseconds. The columns follow the actual order.

| Metric | A1 | B1 | B2 | A2 |
|---|---:|---:|---:|---:|
| Host CPU busy | 56.65% | 52.75% | 49.22% | 39.69% |
| First present | 38493.937 | 35130.749 | 34206.132 | 35815.958 |
| Renderer initialization | 31954.597 | 28534.348 | 27479.351 | 29334.450 |
| Ray task duration, overlapping | 26256.188 | 28511.808 | 27464.620 | 24436.744 |
| Caller wait | 17522.865 | 13504.355 | 12804.985 | 15774.443 |
| Vegetation setup | 5183.236 | 4633.750 | 4601.438 | 4414.721 |
| Frame interval p99 | 17.129 | 26.934 | 27.870 | 37.653 |
| Maximum interval | 17.352 | 31.446 | 34.383 | 48.233 |

First present came 3.363 and 1.610 seconds earlier in the two pairs. The
observed mean difference was 2.487 seconds, or 6.69%. The worker itself took
longer in both candidate runs. Time inside initialization outside the worker's
duration fell from 5.698 and 4.898 seconds to 0.023 and 0.015 seconds.
The caller still waited 12.805 to 13.504 seconds for the pipelines.

All four sessions completed 245 frames without engine errors. The first-present
checker accepted both build pairs with unknown cache state. None of the 976
intervals exceeded 100 ms. The high percentiles varied in both directions.
Phase totals reconciled within rounding. The installed selection, receipt, index
and pack retained their digests and timestamps after each run. Physics digests
matched all five earlier controls.

This short comparison supports the overlap on this configuration. It cannot
establish reference cold-start performance, a frame pacing improvement, peak
memory, visual equivalence, or a typical gain across other drivers and CPUs.
