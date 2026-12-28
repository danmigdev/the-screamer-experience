# #363 | Scripted steering across the grid countdown

## Goal and prior observations

In a private fixed-clock control using one installed CPU selection,
holding an injected steering request across the start changed steering
and chassis orientation on the first advancing clock sample. Neutral
steering and an early release produced identical traces. This was an
engine observation. The timing of the original game and physical device
response remain unmeasured here.

## Design

Reuse the invented scene from the [wheel sample tests](../../tools/test_s2_wheel_samples.py).
Run three isolated headless single-player sessions using the same light
throttle and a neutral, released or held steering request. Use the existing
script parser and simulation. The script supplies controls before the
race clock advances. The arcade driver consumes them on the first active
step and the physics trace records the resulting steering and chassis
pose. Check the clock, the stationary grid, equality of neutral and
early-release traces, and the onset of a genuine response in the held
case. Keep the physics trace independent of the optional wheel sidecar.

## Verification

Each new control uses a disposable working directory, private settings
and record paths, a missing local cue override and disabled music. The
headless simulation needs no renderer, network, original files or physical
input. No runtime, CLI, selector or generation changes were necessary.

The existing CI suite includes this module. From `tools/` run
`python -B -m unittest test_s2_wheel_samples` with the release executable
in `TSE_INSTALL_TEST_EXE`. Setting `TSE_S2_SETUP_TEST_EXE` selects the opt-in
build for the same control and enables the previous wheel sidecar tests.
With Python 3.12.6 and the two Windows review builds based on `d4a473d`,
the release run passed 3 tests and skipped the 7 sidecar tests. The
opt-in run passed all 10. The 8 `test_s2_driving_probe` reader and
comparison tests also passed.

On each build, all three sessions produced 301 complete single-car
records in five simulated seconds at 60 Hz. The first 180 records had
zero scene time, speed and steering, with unchanged position. Steering
requested two seconds before GO and cancelled half a second before it
matched the entire neutral trace byte for byte. Holding that same request
through GO until half a second after it changed steering and forward
direction on record 181, the first advancing sample. Position differed
by record 182. The test only requires that positions diverge while the
request is held. It pins no steering angle, displacement or track value.

This checks the latest scripted state consumed at the start. Identical
outcomes cannot establish how often inputs were polled before GO. Focus
changes, hot-plug, keyboard repeat, pad mappings, profile persistence and
visible game timing remain outside this check.

## Review follow-up

The initial test also passed two incorrect inputs on both review builds.
An injected release after 0.005 seconds left one active steering record
and enough momentum to produce a position difference. Keeping the same
steering command active through the intended release also passed.
Add a relative comparison using the driver's existing steering smoothing.
The response should stay above its first deflection for the rest of the
hold. After a settling interval it should fall below that deflection in
magnitude. Verify both negative controls and the ordinary run, keeping
the fixture free of fixed steering angles and displacement thresholds.

The test now compares each remaining steering sample before the half-second
release with the first active response. It checks the largest absolute
steering from 0.75 seconds to just before 1 second, while throttle remains
constant. This leaves time for the arcade steering filter to settle.

The focused CI runner loaded `test_s2_driving_probe` and
`test_s2_wheel_samples` with the review-11 builds. Release passed 11 tests
and skipped the 7 opt-in sidecar tests. The opt-in build passed all 18.
In separate temporary runs on both executables, changing only the held
script in memory reproduced the one-frame pulse and a continued request
through the release. The new hold and release assertions respectively
rejected them. The ordinary script passed on both builds. The checks
measure the simulated response, with no claim about physical key state
or the exact number of input polls.
