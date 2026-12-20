# Shadow moving wheel clearance (#255)

## Goal and observation

Keep the four rolling tyres clear of the Shadow body and liners over the
race and impact poses of #125. Its earlier measurements compared the
generated triangles in the drawn body's frame. The level rig and exterior
rotation passed. Steering and suspension travel combined with relative
chassis and body tilt resulted in 918 tyre intersections out of 98,432
sampled poses, including 116 against non-matte surfaces. Both right tyres
intersected at step 6493 on the second instance of this body in the race.
This concerns geometry added during local generation. No original program
logic or constants are required. The two paint variants share this model.

## Design

Hash the private CPU v45 and v47 inputs, corresponding extractions and
recorded scenarios before and after the task. Reproduce the witnesses
against the source-identified model. Measure the relative tilt and swept
volumes at each corner and determine how little the wheelhouse needs to
change. Preserve artwork, rigid bounds, suspension, steering, wheel centres
and the handling model. Any change to generation needs a new revision and
new recipe pins coordinated with the other car work.

## Verification and evidence

Use invented geometry to cover the repair. Repeat the two witnesses, all
five trace scans, the level rig, exterior rotation, tyre support and contact
checks. Compare unaffected parts and payloads, trace hashes and exterior
views and inspect a 15-second driving clip at 1920 by 1080 and 60 Hz. Keep
the recorded data, diagnostic models, images and videos under ignored
work directories. Report any sampling limits and distinguish candidate
checks from the final installation.

## Diagnosis

The CPU v45 and v47 receipts matched 356 generated payloads each, the
extraction members and all 47 tool pins in their matching source trees.
The #125 checker reproduced both right-wheel crossings at steps 6492 and
6493 on both generations. The recorded rear-right cases account for 867
of the 918 intersections. Every corner is affected at least once.

The earlier wheelhouse sweep rotated the tread around a stationary wheel
centre and added travel in body space. In ScreamerSuspension.cpp the
whole body rotates at a height of 0.55 m on the centreline. The wheel
rises with its spring mount on the tilted plane, then moves along the
chassis vertical. In body coordinates this moves the centre longitudinally
as well as vertically. The measured longitudinal displacement reached
30.7 mm. Reconstructing the moving centres from the body basis, travel
and model pivots matched all trace positions to within 0.061 mm per axis.

Use the model's axle and tread centre relative to this pivot, find the
spring plane height from the rotated up vector and transform the entire
steered wheel into body space. Keep the existing steering, travel, pitch,
roll, taper and construction margin.

## Keeping contacts stable

The moving cutter alone cleared the witnesses and 324 imposed combinations
of slope, steering and travel. It also changed the extreme width by up to
0.4 mm and changed the points used in ScreamerCollision.cpp. Keeping all
the old convex hull vertices on the visible surface would put vertices
inside the rubber in the imposed extreme poses at every corner.

Generate both wheelhouse profiles from the same local shell and wheels.
Draw only the new one. Store the existing shell's indexed positions as
a separate contact-only part for the same owner. Reserve SCRM kind 6
for this purpose and validate its range and revision. Keep the existing
shell fallback for earlier content. Compare all indexed positions against
the prior body before passing the candidate on for byte-level trace tests.
The new repair uses revisions 7 and 8 (with mirrors). Older cuts require
fresh generation from the original panels.

## Candidate checks

The private run under `work/255_shadow/20261218_135941` uses the CPU v47
pre-repair export and the #125 trace set. The scan transforms the actual
steered tyre triangles into the drawn body's frame. It reuses the #125
triangle-distance measurement and compares the sample identities against
the previous pass. All 98,432 poses in the race, rear, wall, T-bone and
side tests are present. Crossings fell from 918 to zero. Minimum gaps
were 35.25 mm front left, 30.26 mm front right, 24.64 mm rear left and
21.83 mm rear right. The rear-right minimum is at race sample 6492.
At 6493 the right front and right rear have gaps of 31.20 and 21.94 mm.
The recorded tread-to-road penetration maximum remained 0.031 mm or
less. These measurements reuse the original recorded poses. A fresh
native trace comparison still needs to verify the combined engine build.

The combined private MAP1 candidate has the same rendered triangles as
the scanned cut. The contact shell reproduced all 134,076 indexed
positions of the prior body byte for byte. The other 70 parts, including
the four tyres and four hubs, matched by indexed vertex bytes and part
metadata apart from relocated starts. The atlas and trailing data and
all 19 neighbouring MAP1 sidecars matched. Repeating the repair returned
unchanged. A first validation from the #125 checker process picked up
that tree's older revision-5 validator. The current generator's validator
passed in a separate isolated process with the candidate source tree.

The #125 level rig passed all 180 poses with at least 25.07 mm clearance.
The 900-frame exterior rotation used its recorded draw transforms with
the revised triangles. Minimum gaps were 25.07 mm for rubber and 38.45 mm
for hubs, and all 3,600 road measurements matched baseline exactly. All
324 additional extreme steering, suspension and combined body-slope poses
cleared the tyre, with at least 9.84 mm remaining. The asset-free native
tyre support, banked turn and sliding verge tests passed.

The earlier bonnet tests caught a compatibility regression when upgrades
of already cut revision 2 and 4 panels were rejected outright. Keep their
paint and glass repair under the historical revision 5, including cache
reuse. Revisions 5 and 6 remain readable. Only a fresh cut can produce
the new revision because the original fender boundaries are needed.
The mirror test now centres the invented single tyre so that its repair
preserves the fixture's four hub positions. The previous fixture moved
only one hub and correctly failed the model identity guard.

The default 544 by 320 sphere run reported three findings in 1,584
views. All three are single enclosed pixels on the body at full
droop and positive steering, radius 9 m, elevation -48 degrees,
azimuths 150, 195 and 210 degrees. There were no back-only pixels.
The same three complete body views had zero enclosed or back-only
pixels at twice, three times and four times the width and height.
At triple resolution the original pixel centres sample the same rays
and all three connect to the exterior. Magnified local masks show the
narrow open wedges at the arch silhouette. One extreme magnification
also has an isolated back-only sample at the edge away from the test
ray. Keep the default nonzero result and the higher-resolution
diagnostics for comparison against the native renderer. No thresholds
or checkers changed.

After the compatibility correction the fresh and cache-reused builds
both reproduced the same candidate bytes. The local review retained
96 passing synthetic checks across the repair, mirror, bonnet, glazing,
interior, animation and generation part-table tests. Input hashes matched
again at the end.

For cockpit diagnostics, direct enumeration was replaced by the #258
private broad phase after the unfiltered job became slow. It skips only
disjoint boxes. Parity checks against the project's intersection tests
passed. The v47 cockpit sidecar has six sampled static vertices outside
the shell on both versions. Its edges crossing the shell by over 10 mm
increased from 78 to 82. The updated #258 cockpit in the private
`lowered` candidate passed on both versions with zero outside samples,
zero such crossings, no degenerate triangles and no wiper points off the
glass. Use the updated interior for combined review. The engine checks,
video, full recipe revisions and maintainer approval remain with the
integration run.

## Course staging follow-up

When dropping the course geometry, KeepCarsOnly shifts the index starts
for bodywork, glass, lamps and wheels. The extra fixed contact range must
also follow that compaction. Exercise the real procedure with synthetic
triangles before and after the change, then check the retained reference
points on the generated car.

The private native probe failed on the unpatched version. After shifting the contact range, it passed with a synthetic car and on all twelve generated layouts. The first and the second compaction call preserved all 134,076 contact positions on each layout.
