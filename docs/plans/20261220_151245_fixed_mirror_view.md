# Keep the driving view during mirror adjustment (#259)

## Goal and observation

The maintainer reported that aiming a mirror changes the driving view. In
the reviewed build, selecting a pan or tilt row calls PreviewMirror after
the race camera update. It replaces the target, up vector, vertical field
of view and projection near plane for the entire scene. The eye itself
does not move. This happens even with no change to the requested aim.
The adjustment menu is a remaster feature. No original data is needed.

## Design

Keep the normal cockpit camera throughout pause. Only seat height and
reach may move the eye. Pan and tilt continue to rotate the selected
reflection from the current seated eye. Keep the driving projection,
visibility and depth effects independent of the selected menu row.
Some passenger mirrors fall outside the driving view. Give the player a
small independent view of the glass when needed, without moving the
scene. Use the actual mirror geometry and the same reflection and damage
rules. Preserve apply, cancel, defaults and the per-car save format.

## Checks

Exercise centred and offset seats, all available mirror axes and both
limits with synthetic geometry. Check that the normal view stays fixed
including the eye, orientation, field of view and projection. Verify
the release build, native and Python suites and the installed menu flow.
Compare paused road and cabin landmarks, reflections, the simulation
clock and unchanged driving traces using private local content when the
interactive session has ended. Keep captures and runtime files private.

## Input changes requested during review

The earlier implementation assigned the cockpit to F2 and opened its
pause menu with P. Esc went straight to the original replay question.
The maintainer requested C for the full camera cycle and Esc to open
adjustments as soon as the grid appears, before green. Preserve saved
view identifiers. Cycle from near chase to cockpit first, then bumper,
far chase, trackside and orbit. Retain the original question behind an
explicit pause action, and preserve the direct question at race end.
Keep the current camera choice when returning from the editor, including
when the driver opened it on the grid from an exterior view.

## Local verification

Tested the installed release build with the full HD profile. All 357
installed files matched the generation manifest. A keyboard test on the
grid opened the cockpit with C, paused with Esc and saved a seat change.
It returned to near chase after the six views. F2 and P alone did not
switch views or open pause. The menu script passed all 52 checks,
including cancel, defaults and per-car persistence.

Compared 1080p captures in daylight from the cockpit and at night from
chase. The road and dashboard stayed fixed across 20 paused comparisons.
The twelve pan and tilt changes affected only the selected reflection.
A second pause while driving held the simulation clock steady for 98
logged frames. The original chase view returned after editing from chase.

All 12 native suites passed. All seven cars matched the reference driving
traces in both directions byte for byte. All 10,094 position rows also
matched apart from wall time. Captures and logs stay private.

All 924 distinct Python cases passed across the shared runs, including
the optional offline setup and local content fixtures. First-repair
tests used the original unrepaired export. The menu audio test passed
all 27 checks with the original CD. A separate run without the disc
reproduced one synthetic music failure on both the reference build
and this build. Their synthetic mixes were byte-identical. No sound
code or thresholds changed.
