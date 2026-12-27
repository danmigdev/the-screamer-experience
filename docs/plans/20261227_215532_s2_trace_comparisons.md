# #369 | Compare simulator evidence across capture paths

## Goal and observation

The [repeatability probe](20261227_205420_s2_driving_repeatability.md)
confirms deterministic headless motion for repeated runs of one input
script. The earlier paired run covered all 240 layout and model choices.
The card also calls for headless and rendered comparison with fixed
inputs. A matching file digest alone cannot quantify a deviation or
prove that a rendered run used the same controls.

## Design and verification

Inspect the existing C++ trace writer, clocks and command handling
before choosing how to compare captures. Validate the capture identity,
actual sample alignment and control history for repeatable measurements.
Use invented traces to check false matches, unequal clocks, changed
controls and known motion differences. Prefer the already supplied
engine, silent generated sample inputs and temporary profiles.
Keep independent original measurements separate and preserve released
CLI traces. Record any unavailable observations and remaining work.

## Clock alignment and controls

The [headless loop](../../src/Race.cpp) advances from index zero
through 720 inclusive at 60 Hz. With the same controls the fixed-step
[render loop](../../src/main.cpp) presents 721 frames but first updates
the scene once at time zero during lighting setup. The first private
comparison found 722 records in the rendered trace. Its first two
records were identical. Removing only the setup record produced
exactly the headless file, including its header and all contact fields.

Add `--compare-rendered` to the [driving probe](../../tools/s2/s2_driving_probe.py).
This requests one extra 640 by 360 native run per script with music,
ray-traced shadows, Streamline and vertical synchronization disabled.
The device can still initialize DXR resources. Keep
headless repeats and their report intact. Require the exact rendered
frame count in the engine log, the extra time-zero record and the
duplicate pose before comparing every aligned byte. Retain the raw
rendered digest separately. A difference in either the repeatability
or cross-path check fails the command.

## Results

The private opt-in build from the merged development tree ran one
installed CPU model and layout with two headless launches and one
rendered launch per script. Coasting, steering and braking all passed.
Each comparison had 721 aligned samples. All three aligned trace
hashes matched their respective headless controls. The maximum absolute
deviation for speed, lateral speed, yaw rate, steering and all three
position components was zero. Script files were identical for each
pair. This does not measure delivery from physical controls.

From `tools/` the pinned Python environment passed 27 tests with no
skips using `-B -m unittest test_s2_driving_probe test_s2_installed_races test_release_baseline test_no_local_paths`.
Controls rejected an altered or absent setup record, incorrect clocks,
an incomplete renderer report and a change to motion despite exact
headless repeats. No native changes. Keep #369 open for the original
measurements, other combinations and driving tolerances.
