# Installed cockpit integration (#154)

## Scope and evidence

The earlier local generation built a single cockpit even though the game
has a picture for every model. The six ordinary cars have two entries
each. The special car is unlocked separately and has only one entry.
Use the archive identity, geometry and original cockpit picture for each
body. Refer to the individual body plans, #258 cabin work, #21 mirrors,
#259 pause adjustments and #122 colour tables for measurements.

## Design

Stage the fitted cockpit and mirror builders on top of the combined
body and paint verification. Rebuild the same global cockpit buffer for
both paint choices. Reject any difference outside the colours of paired
models. Verify real cockpit parts for all models, and retain the original
lock on the special car. Keep the chosen Tiger wheels exactly as exported.
Append breakaway exterior mirrors after the HD pass and validate the
whole result before replacing the scene. The central-seat canopy must
keep its centred eye. Evaluate any electronic display separately with
the maintainer. Never point a reflector into an opaque rear panel.

## Tests and evidence

Use an invented multi-cockpit fixture, inspect forward and reverse outputs,
test the actual generation pipeline, install privately, and run in-engine
visual, menu, collision and replay checks. Record any defects per car and
capture the baseline and the candidate privately. Build in an isolated
directory. No release. No change to the user's active installation.

Pilot two validated 13 paint jobs with fitted cockpits and mirror hardware. Road captures found hard sunlight at the Tiger cowl, side trim across the Hammer and Panther mirrors and limited reflected views on several cars. Retest the revised seals and individual mounts with the same cameras before approval.

The sealed cockpit pilot passed all 13 HD paint jobs, placed the driver in the central seat of the special car and contained 7 models with 320,342 triangles. Five new centre mirrors fit a 1920 × 1080 view. Optical checks kept the centre ray on the road through the rear wing opening where available. No electronic display is enabled. Both driver-side mirror plates on the centred car were fully in view. All 14 side-specific impact probes detached the struck mirror, preserving the opposite one and restoring both after repair.

Created v64 and CPU v65 as new locks for the revised trim, cockpit fittings and mirror views. The native build and all twelve native suites passed. The first 134 Python tests found a missing headliner field in a fixture and two checks expecting the preceding revision. Restored the fixture and updated those expectations for a focused rerun. Fresh full generation and in-engine day and night review are running locally. Keep follow-up wheel and steering revisions separate until verified.

The corrected fixture and recipe checks passed. The focused run executed 56 cases with one opt-in local asset check skipped. Separate native checks passed on the prior installation with 502 menu assertions and unchanged forward and reverse traces of 721 samples each. The earlier CPU v61 content installed privately with every one of its 357 hashes intact. On the first two CPU v65 tracks, each Tiger body triangle before the appended mirrors and all eight stock wheel parts matched the approved candidate. The first course also matched the independently assembled pilot for the full car scene, cockpits, paints, HD table and driving data. The bright line along the dashboard was traced through the side window and trim across a single continuous triangle. It is an illumination boundary.

CPU v65 completed 79 stages and supplied 357 files. Private installation matched every hash. All 12 layouts passed the paired body, wheel, paint and original contact comparisons. The native mesh and colour probe verified all six paired models and the separate prize on every layout. The menu harness exercised 13 launch requests and 312 assertions with the award both locked and unlocked. No content was activated for the user.

The maintainer accepted the cockpit layouts in the seven-car gallery, including the instrument update on the Shadow and the original Tiger wheels. Personal certification is separate. The latest CPU v71 first layout matched all twenty matching scene and sidecar hashes of the private capture build, including the HD surfaces, cockpit, drive, motion, and contact data. The guarded model check keeps the selected Tiger shell and all eight wheel parts, allowing only the fitted mirror additions to the shell. The native suites passed. An earlier integration run used a stale setup and a synthetic audio fallback because the worktree could not see the original CD. Repeat the Python suite with a byte-verified copy of the rebuilt binaries in the private test directory under the real source tree. No change to the audio threshold.
