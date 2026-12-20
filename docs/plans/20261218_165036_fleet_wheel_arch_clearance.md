# Wheel clearance for the original fleet · #22–27

## Goal and constraints

Respect the maintainer’s choice for the Tiger. Keep the approved body design, original wheels, their own centres and all existing animations. Leave every wheel draw, the original collision mesh, solver and classic handling intact. Limit changes to the visual arch geometry of the six cars using the original wheel sets. Shadow has its own procedure in #255. Keep generated assets and reports private.

## Measured behaviour

The non-Shadow adapters size their wheelhouses about the middle of the tread. The original wheels steer around pivots often close to the inboard sidewall. In the engine the body also rolls and pitches independently of the wheel transforms. A neutral tyre clears its arch on the level rig, yet the crown of the tread can extend through a painted panel while driving.

For the private comparison, replay the 130-second MAP1 race recorded with the v71 candidate through the #125 body transform. The full trace is identical to the earlier #125 baseline. Check the header, cadence, finite values, owner swaps and four corner positions before using any sample. The lighting test failed independently after the complete physics run. Keep that failure open. Tread-road outliers in this trace are already present on the earlier baseline and require separate analysis.

We measured all 249,632 non-Shadow tread poses. Exact triangle queries identify the crossings. A conservative bound on maximum vertex displacement certifies intervening clear poses. At observed crossings a CPU ray test from exterior camera positions confirmed that tread and non-matte surface segments are visible even when the rest of the car blocks in both directions. Each spinning hub's full disc acts as an occluder. These are geometry witnesses from recorded driving, independent of which camera the player selected. Spin is absent from the trace, so test it separately on the level rig. Clip wheel pictures against opaque texels first. The Bullet rear hub artwork contributes no opaque samples.

## Candidate design

Work on the existing wheelhouse operation, using the original mounting point, local tread limits, radius and sprung-body motion. Derive a bounded return from those measurements. Adjust crown panels only where the new envelope reaches the original pressing, preserving trim, artwork and wheel centres. Keep the original inner skin closed and validate after subtraction. Candidate geometry must be reviewed from the same exterior cameras before integration.

| Car | Diagram of observed locations | Change to test |
|---|---|---|
| Tiger | FR ↑ and RR ↑ | Local crown relief only. Keep the original wheels and the selected shell outside these returns. |
| Hammer | FR ↑ | Clear front shoulder at bump and steering lock. |
| Rising Sun | FL ↑ and FR ↑ | Account for the stacked front panel edges without collapsing them. |
| Panther | FR ↑ and RR ↑ | Allow front steering and rear tilt at the upper lip. |
| Yankee | FR ↑ and RR ↑ | Protect the low sloped panel and retain its edge divisions. |
| Bullet | FR ↑ and RR ↑ | Give the rear shoulder a return under tilt. Keep the tail and jets unchanged. |

FR, FL and RR identify the observed front right, front left and rear right corners. Apply the same model-derived rule on both sides. No model-specific measurements enter the implementation.

## Validation

1. Rebuild the six bodies privately. Check original wheel bytes, matched owner ranges, recipe independence, unchanged contact sources and correct materials.
2. Repeat each 180-pose level rig, checking the opaque spinning hub separately from the tread. Repeat the race with both full and non-matte surfaces. Confirm previous witness suppression from matching views. Keep threshold and classification unchanged.
3. Exercise the other four verified #255 scenarios once available. Compare the unrelated body, trace and tyre-road readings against baseline. Repeat synthetic adapter regressions and car checks.
4. Integration owns fresh locks, native runs, comparisons, sign-off and CI. Do not edit historical recipes.

## Decision and measured results

We tested changing only the generated wheelhouses. With steering still about the original sidewall pivot and the body carrying extra acceleration lean, a larger aperture conflicts with low glass and changes the chosen pressing. Removing all additional lean in a CPU reconstruction cleared the non-matte surfaces in the race. That would change the actual body transform recorded by the headless trace.

Instead, apply a visual return to the wheel material in raster views. Keep every generated vertex, original wheel, steering and collision transform. Restrict the return to fitted body repairs retaining original contacts. Include the same draws in the replayed ghost. Transform the wheel's local position to the actual sprung-body axes and apply a curved boundary at the crown. The top includes the existing bump travel and 40 mm of visual headroom. The return ends at the nominal radius to preserve the lower tread at full lock. The correction does not change ray-tracing geometry or the existing underlying intersections. No new generation input or recipe change is needed for this draw-only solution.

### Private CPU comparison

The second recording with the corrected lighting checks provided a full race plus four impact grids. Every trace matches the earlier #125 baseline byte for byte. Of 453,768 recorded poses on the six other models, 4,167 intersected non-matte surfaces. Check both endpoints and the interior stationary point of the curved limit along each intersection segment.

| Model | Non-matte tread poses | Race segments | Impact segments | Additional opaque rig segments | Remaining segments in the raster aperture |
|---|---:|---:|---:|---:|---:|
| Tiger | 917 | 8,259 | 5,204 | 0 | 0 |
| Hammer | 342 | 5,634 | 1,044 | 16 | 0 |
| Rising Sun | 712 | 24,132 | 7,536 | 150 | 0 |
| Panther | 569 | 10,706 | 2,365 | 0 | 0 |
| Yankee | 312 | 5,624 | 578 | 0 | 0 |
| Bullet | 1,315 | 33,084 | 26,107 | 0 | 0 |

All 130,439 segments cleared the boundary by at least 7.35 mm in the CPU calculation. No tested neutral tread or opaque hub vertex was removed at 72 phases. Only the opaque texel rectangles of the original spinning quads enter the rig. Spin is unavailable in the race traces. The separate physical tread-road test still recorded 361 instances over 2 mm on the original six models across all grid positions. Those precede this change. A participant in a crash grid is not necessarily the intended target.

### Local tests and pending checks

The updated scene translation unit and both normal and ray-enabled PSMain variants compiled. The native tyre-support suite passed with synthetic tests covering scope, hub rotation, spring displacement, steering and the curved boundary. Engine captures with the changed shader and fresh trace comparisons remain with integration. Verify close side views under lean and the top of each wheel under compression, including when damage is enabled. Check reflections separately because the raster clipping does not alter ray intersections.
