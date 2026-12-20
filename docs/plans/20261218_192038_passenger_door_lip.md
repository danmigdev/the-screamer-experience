# Passenger door end clearance (#258)

## Observation

The integrated fitted doors pass the in-frame checks. The independent
full three-dimensional control-ray test fails on the Tiger and Yankee.
From the unmodified driver eye, rays to the outer passenger vent can hit
the door return first. The rays are beyond the normal field of view.
Their geometry still matters under a camera adjustment.

## Design

Inspect the exact triangles masking the far vent on each car. Modify the
passenger front return only where its fitted shape cuts a line of sight.
Use dimensions measured from the current cockpit during generation.
Retain existing material roles, controls, driver doors, mirrors, glass,
seating, steering and previously clear panels. Keep the existing test
rays, thresholds and camera unchanged.

## Verification

Record the input hashes privately. Use invented data for an isolated
geometry test. Run the existing full-door control check separately on
each affected model and verify that untouched assemblies remain
unchanged. Check adjacent components for new intersections. No engine
run, recipe edits, release or change to a user's installation.

## Result

The passenger shoulder now uses the tangent from the original driver
eye to the outermost control on the far side. The setback tapers along
the front part of the padding, retaining the glass channel, pocket and
the existing weatherstrip. No dimensions from either car enter the code.

Both original local checks reproduced the obstruction. The corrected
Tiger cleared all 272 candidate rays, including the 136 previously
blocked. The Yankee cleared all 160, including 68 previously blocked.
The unmodified seated road, instrument and reach checks passed in both
runs. The private mesh comparison found no change to positions, normals
or indices outside the passenger panels. No new crossings with adjacent
geometry appeared. The existing joins with the liner and dashboard
retained their previous counts and maximum depths.

The new invented grille test failed against the earlier builder and
passed with the correction. All 19 synthetic cabin checks passed. The
local case was enabled separately for each affected car. The generation
maintainer must pin the corrected builder in a new revision before
collecting evidence on a freshly generated installation.
