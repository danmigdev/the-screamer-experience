# Camera history through graphics transitions (#377)

## Goal and evidence

The previous camera test established that an explicit reset survives preparation and reaches the next frame. It did not exercise the code that requests such a reset. Check whether switching mode at an unchanged display size, changing resolution and the handoff on a restart or replay invalidate the preceding frame. This concerns the shared project renderer and uses invented inputs. No original camera measurements are assumed.

## Method

Review the renderer, frame loop, replay and settings paths. Exercise a real transition with a headless control, without loading assets or creating a window. Keep stable frames continuous. If a discontinuity incorrectly keeps the preceding pose, reproduce it first and make a narrow correction. Keep graphics capabilities, driving and simulation unchanged.

## Verification

On `18f9a44ed49a`, the shared camera history resets at mode changes, display resizes, explicit cuts and backwards scene time. The vegetation pass kept its own previous time and wind until the next real frame. Tree selection could also carry an unfinished fade across a cut shorter than its camera jump threshold. These inputs affect the previous position of trees, grass blades and distant grass in `Vegetation.hlsl`.

Pass the same camera sample to vegetation. Use its previous time for motion and fade timing. A cut uses the current wind and invalidates the tree fade before selection. Preparation leaves wind and tree history intact. A disabled pass still remembers wind on a real frame and settles tree detail when both trees and grass have been off.

The only assignment of the vegetation resources is in `InitVegetation`, private to renderer initialization. The first call to `SetMode` creates the required targets and resets the camera before preparation or rendering. Scene reload retains the resources and resets the camera. Only shutdown releases the resources. There is no independent late replacement that would need a separate first-frame clock.

## Results and limits

- The native camera test uses an invented tree. It starts a normal fade, prepares a rewind without consuming history, resumes the fade, then checks explicit reset, a new fade and backwards time. It checks the previous wind and selected detail level.
- A private CPU harness compiled the mode and resize methods, the constant and tree-selection portions of the vegetation pass, and the real CPU selection code. Device calls, render targets and upscaler capabilities were simulated. It checked the constants and draw list immediately after each transition and the previous time and wind on resumption.
- Seven cases kept stale time, wind and an unfinished fade before the change. Explicit reset, rewind, native to DLAA at equal dimensions, quality with a smaller render target, unavailable upscaling, failed upscaler options and display resize all settled correctly afterwards. Six controls passed both times, covering continuous frames, preparation during a rewind, preparation with both effects off, re-enabling both effects, grass alone and a reset while both were off.
- Both changed renderer translation units compiled with optimized MSVC settings, with and without `TSE_S2_SETUP`, using the existing local shader headers.
- All 29 executables in `tools/test_engine_units.bat` passed. Both tests in `tools/test_no_local_paths.py`, an additional scan including the new plan and `git diff --check` passed.

The frame loop routes recovery and camera changes through the same explicit reset. This was inspected in source. No game session, GPU frame, supported hardware mode, forward seek or visible ghosting was measured. Camera fidelity, moving vehicles, transparent surfaces, HUD and matched native, DLAA and DLSS captures remain open.
