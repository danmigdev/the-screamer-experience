# Correlate countdown intervals and direct-queue submissions (#401)

## Goal and observation

The long 4K Quality run recorded 102.781 ms at interval 105 with simulation
time still zero. Its main-thread wall times included 69.824 ms around the
slot fence and 31.233 ms around submission. Two shorter controls measured
8.046 and 8.125 ms at the same interval. The existing GPU diagnostic stops
after four submissions. These data cannot establish which GPU work, if
any, coincided with the later wait.

## Design

Keep the four-frame diagnostic unchanged. Add a separate opt-in countdown
window paired with the existing frame log. Use the same six timestamps per
command list and the existing post-idle readback. Record the observed fence
target, completion value at acquisition and actual signal for the reused
slot. Identify any earlier measured submission by its slot and signal.
Associate CPU intervals only when the following sampling boundary exists.
Bound all storage and defer output. Keep unsupported timing optional.

Keep presentation, waits, frame scheduling, quality, shaders, game logic,
the CSV schema and the acceptance thresholds unchanged. Do not equate
elapsed queue time with isolated shader cost or compare absolute CPU and GPU
clocks.

## Verification

Use invented sequences for slot reuse, signal gaps, ready fences, unknown
targets, interval 105 and a final frame without a following sample. Build
the affected translation units and run the native timing unit tests without
a renderer. Check affected pacing readers and local-path hygiene. No engine
or GPU sessions in this pass. A fresh controlled run will still be needed
to measure the actual countdown.

## Result

`--gpu-countdown-timings --frame-log work/qa/countdown.csv` requests the
first 180 rendered submissions per session. This fixed window covers
interval 105 in the recorded workload. It does not detect a countdown or
set a timing budget. It reserves 1,080 timestamps and 8,640 readback bytes
plus one bounded array of CPU records. Unsupported queries, allocation or
readback failures warn and leave the timing evidence unavailable. The
ordinary `--gpu-timings` option still requests four submissions.

Each `[gpu-submission]` row joins the zero-based `[gpu-timings]` session
frame to a one-based CSV interval and the device frame ID. Interval zero
means no subsequent sample exists. The target and completed values are
the inputs to the existing slot check. The signal is the value stored for
that slot after a successful submission and present. A positive `waited`
flag means the CPU entered the fence wait. The `source` is the earlier
session frame with the matching slot and signal. It is -1 when there was
no wait or the target came from outside this measured window.

The CPU and GPU clocks remain independent. A fence covers the preceding
queue work through the signal after present. Its wait duration need not
equal the matching command list's elapsed time. The timestamp queries can
also perturb timing. Repeat the same workload with and without the extended
diagnostic before drawing any conclusion about interval 105.

The native timing test passed with invented large counters, skipped signal
IDs, an already-complete target, a wait by frame 104 at interval 105
for frame 102, wrong-slot and current-frame rejections, an earlier-session target
and a missing final boundary. MSVC compiled `Device.cpp`, `GpuTimings.cpp`,
`Renderer.cpp` and `main.cpp` with the opt-in setup definition. The same
four translation units passed the ordinary configuration's syntax check.
All 27 S1 pacing, S2 pacing and path tests passed. No renderer was launched
and no actual GPU result or improvement is claimed.

## Separate hardware follow-up

Use an RTX 4070 with driver 32.0.16.2147. Each session used the same
verified CPU-generated night input with one autopilot car, no music,
low effects, no vertical sync and a hidden window. The swap chain was
resized to 3840 × 2160 before measurement. Quality rendered at 2560 × 1440.
Use a fresh private profile and one direct launch per CSV. The front
end can overwrite a shared CSV on later sessions. Only correlate the
session that wrote the retained file. Submission 179 needs a following
sample to report interval 180.

All four 245-frame sessions produced the same reference physics trace.
Each CSV recorded 244 intervals, 180 at zero simulation time and 64 at
positive time. Values below are milliseconds except the two sampled
peak memory columns in MiB. The GPU column measures process-local GPU
usage, independent of the private memory counter. The median, p99 and
peak include the countdown.

| Extended timing | Median | p99 | Peak at interval 3 | Interval 105 | First positive | Driving peak | Private | GPU |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Off | 8.260 | 10.094 | 135.379 | 8.035 | 8.876 | 9.495 | 2808.5 | 1077.6 |
| On | 8.176 | 10.148 | 132.962 | 7.999 | 8.065 | 10.148 | 2894.7 | 1076.6 |
| On | 8.260 | 56.837 | 108.906 | 8.161 | 8.103 | 9.970 | 2870.4 | 1076.6 |
| Off | 8.222 | 63.302 | 81.889 | 8.037 | 8.046 | 9.894 | 2855.8 | 1076.6 |

Both off/on comparisons with `tools/s2/s2_pacing.py` were complete
and failed the 100 ms limit. Only interval 3 exceeded it, in three
sessions. The last two sessions exceeded the 35 ms p99 reference.
First present ranged from 27.15 to 28.70 seconds. All 256 positive
intervals were below 11 ms. This fixed-frame, upscaled control cannot
certify native 4K, physical display behaviour or endurance.

Both enabled sessions retained 180 GPU rows and 180 submission records.
At interval 3, frame 2 waited for frame 0's signal. CPU fence time was
131.785 and 107.714 ms. Frame 0 queue elapsed time was 136.596 and
110.625 ms. At interval 105, frame 104 waited for frame 102's signal.
The earlier late spike did not repeat. These independent clocks and
four short runs cannot establish the cause of that original event or
isolate timing overhead. No budget or rendering behaviour was changed.
