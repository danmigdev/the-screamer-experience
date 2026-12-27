# Short matched graphics controls (#401)

## Goal and scope

Measure the same direct 245-frame drive with the combined opt-in release.
Use one CPU installation selection, first model, one local autopilot, zero
opponents, Low effects, VSync off and the default environment throughout.
Keep each process hidden and silent with a fresh disposable profile. Use
frame logging and a physics trace without any image, video or audio capture.

Run the GeForce RTX 4070 at 3840 by 2160 with native rendering and DLSS
Quality. Run the AMD integrated adapter at 854 by 480 native with Low effects
as in the shared-memory example in [S1 release checks](../S1_RELEASE_CHECKS.md).
Check actual output and renderer decisions from the native logs. Compare the
two discrete runs with the matched-run checker. Treat the AMD control as a
different hardware workload and compare only the simulation traces across
adapters.

## Thresholds and limits

Use the existing 100 ms stall limit, 25 ms median and 35 ms p99 native 4K
reference on the discrete GPU, and 33.33 ms median for shared-memory Low.
Report first present separately with unknown cache state. Short direct runs
include the countdown and cannot establish the reference night, rain,
geometry, 7800-frame, split, UI or visual motion requirements.

## Verification

Check the executable digest, installed selector, receipt, index and pack before
and after every run. Compare the prior physics digest. Record host CPU load,
driver versions, frame intervals, warnings and errors, process CPU and private
memory, and available GPU process memory counters. Check that the samples
span the observed render window. Keep raw files private and report aggregate
diagnostics only.

## Measured configuration

The combined Windows opt-in build from `build.bat release s2setup` had SHA-256
`d9f1fffa25291445fc991d5faf2c83480c0f38b7ab38ed1a5fec95a6828a6427`.
All six invocations used the same first installed layout, roster and model.
The installed selector, index, receipt, pack and executable retained their
digests and modification times. The fixed physics trace had SHA-256
`4cf66c6cd2bd210702bf843cdc341de36631b8612ba3cd508f60573349342c0e`
on every run and matched the earlier controls. No engine error was logged.

Windows initially limited the hidden client and swap chain to 3840 by 1661.
The initial request and a second attempt to size only the hidden child window
both finished at that size. They are **clamped trials**, with first presents
of 31.271 and 30.348 seconds at 46.92% and 42.27% host busy respectively.
Their maximum intervals were 7.316 and 8.429 ms. Neither was a 4K run.

For the three **resized 4K** controls below, the local sampler checked the
child PID, window class and hidden state before posting `WM_SIZE` to that child.
The physical display and hidden client remained unchanged. Native logs confirmed
the swap chain changed from 3840 by 1661 to 3840 by 2160 before race view
preparation. Final render sizes were 3840 by 2160 native and 2560 by 1440 at
DLSS Quality. Both used RTX 4070 driver 32.0.16.2147.

The Radeon control used the original 854 by 480 client and swap chain with
driver 31.0.24002.92. The engine reported a shared-memory GPU, raster lighting,
two nearest light groups and no DLSS. `Renderer::PrepareRace` returns immediately
on shared memory. The initial QA script expected a discrete view preparation
line. The AMD summary was derived from the same raw counter series after
checking the shared-memory decisions and actual initial and final dimensions.

## Timings

The columns retain all 244 intervals per run. Times are milliseconds. The
Quality repeat followed the Radeon run after host activity dropped.

| Metric | Resized native | Resized Quality | Resized Quality repeat | Radeon Low |
|---|---:|---:|---:|---:|
| Host CPU busy across process lifetime | 68.06% | 99.33% | 62.59% | 96.93% |
| Renderer initialization | 27562.830 | 49188.824 | 30868.665 | 27670.825 |
| First present | 34570.606 | 62306.122 | 37453.352 | 31713.438 |
| First interval | 5.085 | 8.990 | 6.488 | 65.741 |
| Median | 6.379 | 6.391 | 6.149 | 11.115 |
| p99 | 9.163 | 55.457 | 8.853 | 30.414 |
| Maximum | 12.176 | 139.210 | 125.505 | 65.741 |
| Intervals over 100 ms | 0 | 1 | 1 | 0 |
| Maximum with positive simulation time | 12.176 | 33.490 | 7.864 | 23.001 |

Both Quality runs failed the stall check. The busier run also exceeded the
45-second first-present reference, with unknown cache state. The native and
Radeon results were inside the proposed interval targets for these short
controls. The matched-run checker found the same driver, adapter, output
sequence and physics trace for each discrete pair. Both comparisons still
failed because the Quality runs stalled. The Radeon was checked separately.

### Interval 3

Both stalls occurred at the third recorded interval with `sim_s` equal to zero.
Each file contained 180 zero-time intervals during countdown and 64 positive
ones starting at interval 181. The last timestamp was only 1.0667 seconds.
The positive-time maximum is a diagnostic split. The full statistics above
include both stalls and the first interval.

| Main thread measurement in ms | Quality | Quality repeat |
|---|---:|---:|
| Interval 3 | 139.210 | 125.505 |
| Fence wait | 136.214 | 123.180 |
| Command recording | 2.206 | 1.746 |
| Physics | 0.000 | 0.000 |
| Trace measurement and write | 0.250 | 0.211 |
| Coarse main thread CPU | 0.000 | 15.625 |

`Device::BeginFrame` checks the slot fence before resetting its allocator.
Two frames are in flight. The third submitted frame first reuses slot zero,
so this interval can expose the wait on the first frame. The native control
with the same resize spent 4.640 ms in interval 3. No further resize occurred.
The Quality stalls repeated under different host loads despite a 24.853 s
difference in first present.

The DLSS branch of `Renderer::PrepareRace` prepares one slot. During that pass
`StreamlineDlss::Evaluate` requests resource allocation and `RecordFrame`
returns before post-processing. Actual DLSS evaluation and the later passes
still run for the first time on a real frame. These are candidates for GPU
timestamp measurements. Host fence time alone cannot identify the responsible
pass or rule out an interaction with resizing, driver scheduling or profiling.

The [first-use control](20261227_231542_s2_first_use.md) tested
post-processing preparation in isolation. Both repeat trials still
stalled. The experimental source change was withdrawn.

## Sampling coverage

| Per-process measurement | Resized native | Resized Quality | Quality repeat | Radeon Low |
|---|---:|---:|---:|---:|
| Paired CPU and GPU samples | 2274 | 3974 | 2452 | 2099 |
| Samples in render window | 102 | 147 | 107 | 181 |
| Longest gap inside window in ms | 16.23 | 19.90 | 16.24 | 19.11 |
| Sampled process CPU delta in ms | 63531.25 | 80171.875 | 68234.375 | 22359.375 |
| Peak private MiB | 2373.281 | 2697.141 | 2520.133 | 761.613 |
| Peak GPU local MiB | 674.883 | 940.769 | 940.766 | 259.484 |
| Peak GPU non-local MiB | 155.711 | 165.309 | 164.996 | 0.000 |
| Peak GPU shared MiB | 155.711 | 165.309 | 164.996 | 128.168 |
| Peak GPU dedicated MiB | 674.883 | 940.769 | 940.766 | 131.695 |
| Peak GPU committed MiB | 830.594 | 1106.078 | 1105.762 | 259.484 |

Windows process counters and GPU Process Memory counters were sampled with a
15 ms sleep. Each GPU column sums the PID's instances at each sample before
taking the peak. Two instances contributed during rendering on the discrete
GPU and one on the Radeon. The columns overlap and their peaks can occur at
different times. The measured CPU delta includes worker threads. Samples
spanned the first countdown log receipt through the final rendered-frame
summary. Console delivery and final synchronization affect those bounds.
Inter-sample peaks, per-pass GPU time and visible motion remain unmeasured.
