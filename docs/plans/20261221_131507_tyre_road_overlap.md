# Opponent tyres on banked road surfaces (#263)

## Goal and reported behaviour

Reproduce the sustained front-left overlap from the default ten-car race,
separate contact measurements from visible geometry and identify a safe
place to correct the displayed wheel pose. The issue reports a 13.33 mm
peak at zero-based frame 1830 and two sustained runs above 2 mm. These
are observations from a simulation, never tuning inputs.

## Investigation

- Use the release executable at the merged baseline and local generated
  content in an isolated working directory. Follow the issue's 130-second
  command without overriding the car, grid or driving mode. Keep all raw
  traces, source data and diagnostic output outside the tracked tree.
- Measure the peak and intervals at 60 Hz. Compare suspension travel,
  wheel support and contacts with the other cars and wheels.
- Trace the wheel transformations through the renderer. Check the actual
  displayed tread against supporting road triangles independently of the
  contact probe. Check the two long intervals and a control.

## Constraints and verification

Keep the 2 mm diagnostic, wheel selection, steering pivots, collision
response and headless simulation unchanged. Use any measured evidence
to choose a correction. For a future implementation, test synthetic
bank and seam cases, bump and droop, arch clearance, replay and reflections,
external side views, contact scenarios and byte-identical race traces.

## Baseline evidence

Baseline f2c1fec has the same source tree as the tested release build
at 44a8fd2. Both 130-second runs used the local v0.12.0 installation
and produced 7,801 frames for ten cars. Use the command from #263 once
with `--physics-trace` and once with `--wheel-view-trace`. The SHA-256
digests were as follows.

- Physics `09ae8944958f907ddbc3afad2d3cb743da7e1da65dd3f6c5df16fed0af0b1714`
- Display `360789b2980e9d7b7137c54df21810476caaa15c6bf6c78d1de12d28fa3f5e03`

In slot 9 the records matched in every field. The front-left cylinder
exceeded 2 mm on frames 1796–1855, 4091–4093, 4158–4207, 6466–6557
and 6565–6577. Both records peaked at 13.327 mm on frame 1830. Neither
long run had a reported car contact. Only the two control slots had
different wheel positions between traces.

## What changed since the report

The [rounded shoulder change](20261218_222713_round_tyre_shoulders.md)
retained the original tread width and rolling radius. The trace still
samples the enclosing cylinder. Check the physical pivot against the
mesh, then use the displayed centre, unsprung chassis axes and steering
to place the non-spinning tyre triangles. Test vertices, projected edge
intersections and road corners inside tyre faces against the nearest
support layer. Keep the hub separate.

The raw trace is byte-identical to the archived v79 run. Replaying the
same recorded poses with its earlier geometry reproduced
the reported three submerged vertices and 13.329 mm overlap on frame
1830. With current geometry the maximum at that frame is 0.373 mm. The
two long intervals peak at 0.601 and 0.764 mm on the current tread.
Moving the entire assembly up to the cylinder's support would leave
about 13 mm of air under this tyre at frame 1830.

## Wider check using the nearest road layer

Screen all 312,040 displayed tyre poses. Reject distant faces using
bounding volumes, separating axes in projection and the minimum height
of the tread relative to each face plane. Test the remaining finite
triangles and include all raw flags for comparison. The raw threshold
flagged 355 poses. Of these, 22 also crossed 2 mm at the mesh. Another
41 mesh events occurred below the diagnostic threshold. Of the 63 mesh
events, 40 would be missed by testing only tyre vertices. Neither control
slot nor slot 9 exceeded 2 mm on the mesh. The largest measured event
was the left rear in slot 8 at frame 6885, at 16.960 mm. No run on a
single wheel lasted more than two consecutive frames under this test.

## Independent check at seams

The nearest-height rule can select the lower of two faces where they
overlap. To measure how far the tread intersects either surface, clip
each projected tyre triangle against the three sides of every nearby
supporting triangle. The vertical difference is linear across the common
polygon, so its maximum is at a vertex. Restrict road candidates to
the local support band, using the face orientation and area limits in
`CollisionWorld::TyreSupport`. This is a conservative geometric check.
Neither it nor a single camera proves which pixels are visible.

The finite-face test confirmed all 63 nearest-layer events and found
152 more. Of these 215 poses, 212 had their maximum on a road edge.
The largest measured overlap was 20.938 mm at frame 6488 in slot 6,
front left. The raw cylinder flagged only 25 of the 215. Two were on
the repeated control car in slot 7. The longest continuous run on one
wheel was three frames. The original slot 9 front-left case stayed below
2 mm under both tests. Its other three wheels had eight brief crossings.

## Exterior views

Reviewed left-side views at 1280 × 720 with ray tracing and reflections
disabled. The close-camera traces matched the displayed poses in slot 9
at frames 1830 and 6537. Grass blades obscured the contact patch in
the wider views. With the blades hidden, neither view showed the front
left tyre sinking deeply into the surface. The slot 6 view at frame
6488 showed a small notch at the paved edge. These views document the
baseline. The depth measurements come from the triangle checks.

## Diagnosis and proposed direction

The legacy suspension samples three lateral positions at seven fixed
points along the tyre. It multiplies a vertical height difference by
the vertical component of chassis up. On a bank the chassis and local
support can have different normals. At the historical peak, projecting
the same sample along chassis up accounts for 14.11 mm of the 14.19 mm
cylindrical support shortfall. In the current race, correcting that
projection alone would still miss narrow seams between sample points.
This matters on the default grid, which bypasses the classic rival
support adjustment in `src/ScreamerSuspension.cpp`.

An offline experiment clipped the tread and road in the wheel frame
to solve for displacement along the unsprung up axis. Rechecking in
world space reduced the measured intersections in the 215 candidate
poses to numerical zero. The displacement ranged from 1.93 to 19.89 mm.
Of the 215 poses, 194 occurred in isolation on that wheel. Check for
visible jumps as well as static gaps. All 215 were marked grounded.
Adding the full shift to existing travel would take four poses beyond
the 80 mm bump stop, reaching 87.59 mm. A simple lift is insufficient.

Compared the original and trial tyre meshes against the non-matte shell
at those poses. One pose in each set intersected the upper shell. It
was the same pose and every intersection segment stayed on the hidden
side of the existing arch mask with the adjusted offsets. This does
not cover spinning hubs, which the trace cannot reconstruct, or prove
performance, timing or the appearance of a runtime change.

The private comparison script, input traces and measurements are under
`work/263/20261221_131507/`. The diagnostic uses the locally installed
content and the repository's trace and geometry readers. This baseline
used the unmodified engine and generation tools.

For a future change, first build a synthetic seam test in which the
wheel vertices clear the surface but a tread edge crosses it. Include a
rounded shoulder on a bank where a cylindrical lift would create a gap.
Use these tests to assess a bounded display correction that respects
available travel, keeps the tyre and hub together and measures residual
overlap at the stop. Preserve raw wheel centres and the existing
diagnostic. Keep the arch shader's body-relative offsets consistent
with the final pose, including at a camera cut. Test clearance, contact
scenarios, replay, shadows and reflections before accepting any fix.

## Implementation plan

1. Reproduce the seam, shoulder and travel limits on synthetic triangles
   in the native tyre tests. Verify the raw pose, paired hub, arch mask
   and motion history across a cut and the next flat frame.
2. Clip actual lower tread triangles in wheel coordinates against nearby
   support faces. Reject distant layers and leave a small tolerance for
   float precision. Bound the displacement by remaining spring travel.
3. Use only the original split wheel sets on sprung AI cars. Exclude the
   reconstructed control, other wheel layouts and external drivers. Read
   travel from the recorded spring plane and axle heights so replay and
   live views use the same inputs. Keep contact and damage logic intact.
4. Compare the release build with the baseline for all seven model swaps
   in the five contact scenarios. Measure the displayed geometry again,
   including any residual at the stops. Inspect side views and exercise
   replay and reflections. Run the native and Python suites.

## Implementation

Cache the lower tyre triangles and matching hub index when measuring
each original split wheel. The additional query runs after the damage
pass. Skip external drivers, unloaded sections, rigid suspensions,
reconstructed cars, detached hubs and bent tyres. Use the actual drawn
wheel frame, including steering. A cylinder can rule out a road plane
below the whole tyre, but only the clipped tread can request a lift.
Interpolate the height difference at each clipped corner and take the
largest. The supporting face can end inside the contact patch.

Use the existing presentation path for the hub and tyre together. The
correction follows the unsprung up axis. Leave 1 mm of contact to avoid
opening a gap from rounding and limit lift to available compression.
At full droop keep the recorded pose. Fade the contribution from each
face between 5% and 10% of the measured radius to avoid following an
unrelated higher layer. These are presentation tolerances. The raw
probe still reports its original reading against the 2 mm threshold.
Use the final wheel centre for the arch mask, which is also read by
ray queries. Clear the shift each frame, retaining the previous one
for motion vectors. Replay uses only values saved in the recording.

## Verification on the release build

- The synthetic tyre suite covers an edge-only seam on a bank, a
  tangent shoulder, reversed winding, an interior road corner, a ledge
  beyond the tread, another layer above it, suspension stops, a missing
  support or hub, the control, the arch and a cut. All 13 native suites
  passed. The global Python installation initially failed two modules'
  dependency checks. Repeated the full list from `tools/run_ci_tests.py`
  in four groups with the versions in `tools/requirements.txt`. Of 931
  tests, 883 passed and 48 skipped. No errors or failures remained.
- On the full local installation 13 menu scripts passed 810 checks.
  Running the single-track attract script on that index also produced
  eight mismatches because the championship row and track rotation
  were available. Both the single-track and rotation tests passed
  with their respective fixtures in `tools/test_s1_front_flow.py`.
- All 35 physics traces matched the baseline byte for byte. Run the
  scenarios in `tools/check_car_contacts.py` for each of the seven
  model slots in order. All 28 scripted impacts exercised their target.
  The SHA-256 of the lowercase trace digests joined by LF without a
  trailing LF in model and scenario order was
  `c3830e0ee8858f99f79046c57713a342114e9e2153e84f9474c4d6c19ae76ad7`.
  The 14 classic autopilot comparisons on the forward and reverse
  layouts also matched, with 12 seconds per model and layout.
- The same pre-existing failures remain on both builds. With model 2
  swapped into the player slot, the race reports a 254.1 mm body offset
  against the 250 mm check and exits with status 1 after the full trace.
  The body outline exceeds 2 mm in that race and the T-bone cases for
  models 1, 2 and 3. Their maxima were unchanged.
- In the swapped grids, check the selected model and any repeated
  instance in its assigned role. Across the six eligible models, all
  1,284 corrected positions remained grounded. The independent check
  measured 434 above 2 mm before correction and none afterwards. The
  largest remaining overlap among these positions was 1.64 mm or less.
  This comparison covers moved wheels only. The default grid check
  below also includes wheels already at their stops.
- In the default race the new display trace SHA-256 was
  `3f438f9509af6cc45654cb0d44fcd4f36194af8ff2124ad896662713e97ceee5`.
  Compare the 215 baseline candidates and all 734 shifted tyre poses
  in world coordinates with the independent finite-face test. Of 213
  events on the six eligible models, 209 now measure at most 2 mm.
  The slot 6 peak at frame 6488 fell from 20.938 to 1.054 mm. The
  largest displacement was 18.89 mm for one frame. Of 734 corrections,
  353 lasted one frame and 18 exceeded 10 mm. The correction follows
  the road immediately to avoid a lingering gap after a seam. No
  corrected tyre lost contact or exceeded 80 mm of compression in
  this race. The two long runs in slot 9 retained their previous
  peaks of 0.601 and 0.764 mm.
- Four single-frame events remain at the bump stop. Slot 5 at frame
  4177 measured 3.03 mm. Slot 6 at frames 1913, 4263 and 6493 measured
  4.43, 2.51 and 7.82 mm. Both copies of the reconstructed control
  kept their complete display trajectories. The repeated control's
  two original crossings at frames 1727 and 1728 remain.
- In the same check, six tyre poses met the shell before and after the
  change, all behind the arch mask. The trace omits hub spin. Sampled
  eight spin angles at the eight largest lifts on each eligible model
  (384 hub poses). Tested the arch mask and atlas alpha along the
  intersection segments. No exposed crossing was found in the samples.
  Reviewed raster side views at both slot 9 witnesses and the slot 6
  seam. Repeated the latter on both builds with ray-traced shadows and
  reflections enabled.
- All displayed wheel positions matched exactly across 3,293 live
  and replayed frames in a ten-car classic race with 13 camera cuts.
  That race used the existing classic support. To exercise a lifted
  tyre, replayed a separate three-frame sequence reconstructed from
  the default race around frame 1601 in slot 1 ten times. The recorded
  and displayed centres matched their respective reference traces to
  within 0.007 mm. Replayed that seam on wet pavement with the same
  camera on both builds, then disabled reflections on the candidate.
  The two candidate captures matched the live wheel centre exactly,
  11.77 mm from the baseline. The starting lights obscured part of
  the upper wheel in this view. The contact patch and reflection were
  visible. Private checks and captures stay under
  `work/263/20261221_133945/`.

## Cost

The first implementation added about 0.58 ms per frame in two 60-second
headless runs of the default grid without trace output or damage. Reject
faces that clear the enclosing cylinder within the contact allowance
or lie beyond a projected road edge before testing tread triangles.
In two more paired runs, elapsed times including scene load were 3.16
and 3.09 seconds on the baseline, 3.91 and 3.74 seconds with correction.
The difference over 3,601 frames averaged about 0.19 ms per frame.
These timings cover CPU work on this machine. After the optimization,
all 35 display traces matched the first corrected build byte for byte.
All 35 raw traces and 14 classic traces still matched the baseline.
