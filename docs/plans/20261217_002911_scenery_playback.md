# Scenery playback and installation (#18, #119, #120)

## Measurements and design

See the track observations plan for the DOSBox crossings, linked path
format and detail checks. Three vehicle periods agree with distance
along the horizontal quadratic spline divided by the speed from the
user's files. Use linked order, matching the existing spline reader,
and interpolate heights with the node heights on both handles. Apply
distance along the curve from elapsed scene time, including the grid.
Use a stateless lookup so a seek, pause, replay or end screen cannot
integrate extra time. Exclude these overhead models from collisions.
Check direction, interaction, visibility and phase against the films.
Keep any outstanding original behaviour explicit in the report.

Generate the SMOT sidecars alongside the six tracks. Bind each to the
matching atlas and course, validate at install and load, and draw as
separate meshes. Use the existing per-level depth constants as an
initial hypothesis, with no objects at LOW. Preserve the old path
for content without sidecars. Keep the two recipe histories immutable.

## Verification

Run the invented format, loader, motion, deployment and menu tests.
Compare a fresh generation to the six forward payloads. Validate each
layout against the source inventory, film the installed game alongside
the original, exercise replays and attract, and compare the no-sidecar
traces. Share one full regression session including setup checks.

## Initial verification

The assembled case now separates poses from paths. Load each SPOS
block's reflected local transform once, using the original triangles
and material tags. The poses place it in the world at 24 Hz. Static
track triangles for those blocks are degenerate in memory only. On
the first circuit the pre-existing SCRM, lamps, lights and vegetation
metadata were byte-identical. Both pose blocks and all 160 frames
loaded and the projected landmarks matched the authored placement
within 7 cm including seam dilation. In private renders the model
spins over the display on HI and MID and both disappear on LOW.
The aircraft and overpass vehicles traverse the field of view.

The shared run covered 646 Python tests. The one failing installer
fixture provided four coincident points instead of a lap. After
supplying the synthetic lap, the same test passed, including rejection
of stale sidecars. Native checks included 111 scenery checks and
the prior eleven suites. The progress test caught a one-point shift
during HD conversion. Dividing the existing cockpit weight between
the two small stages restored its checkpoints. The full native unit
batch passed on rerun. Both CC0 cases, all 898 menu checks and eleven
legacy trace comparisons passed. Full installed evidence is pending
the six-circuit generation.

## Installed six-track result

Compared the CPU v31 build with the full v30 generation by relative
path and SHA-256. All 242 existing payload files match. The only
new payloads are one SMOT and one SPOS per circuit. The receipt and
generation record reflect the new recipe and inventory. The receipt
digest was 3961c1b855a460eff3949cf07a12a5c9ab2a55b479c72f0733c879b9bfd47cdf.
A fresh installation passed installation validation and both forward
scripts (305 checks).
