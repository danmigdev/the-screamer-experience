# Cockpit adjustment from pause (#259)

## Goal and baseline

Offer optional per-car seat and mirror adjustments while the race is paused.
This is a remaster control. Inspection of the current pause state and camera
path shows that pausing holds the race and the car model supplies a fixed
driver eye. Preserve the underlying prompt, the approved eye and reflection
directions at defaults, the lateral seating position, field of view, race
simulation and replay inputs. No original constants or assets are required.

## Design

Use the existing pause state with a live cockpit preview. Keep a working copy
until the player applies or cancels. Defaults reset the working copy. Store
confirmed settings by original model slot. Limit vertical and longitudinal
travel relative to cabin geometry. Apply independent mirror aim offsets only
to fitted camera-car reflectors, retaining damage visibility and reflection
fallback. No recipe changes.

## Verification

Use synthetic tests for travel, bounds, per-model persistence, reset, cancel,
apply and pause transitions. Build with the private SDK. Check daylight and
night endpoints, centred and offset cockpits, each fitted mirror, damage,
fallback, changing cars and restart with private generated content across all
seven cars. Compare race time, replay inputs and headless traces. The final
visual checks depend on the approved car builds including #21 and #258.

## Implementation and local evidence

The original S1 escape path asks whether to play again and cannot resume.
Use the existing P pause shortcut and the pad Back button for the resumable
pause menu in a live S1 cockpit. Keep Esc, Start and the race-end question
on their existing path. The preview is a lower HUD strip, so the windscreen
and reflectors remain visible. Confirmed settings are sparse entries in the
existing settings file. Failed saves leave the editor open for retry or cancel.

Seat travel uses fractions of the clearance to the canopy, beltline, seat
back and wheel, with conservative caps for head movement. Camera lateral
position, pitch and field of view stay with the generated car. The camera
car's frame constants supply independent outgoing reflection angles, one
degree per step, in local axes. Both ray tracing and sky fallback use the
adjusted ray. Mesh positions, damage and visibility stay in their existing
paths. A loaded mesh scan identifies fitted reflector surfaces by pattern,
cockpit part and side. The original slot survives grid swaps and paint choices.

The release build including shaders passed. Native tests cover travel at
all combinations of endpoints and defaults for centred and offset eyes,
mirror identification, saving, reloading and malformed offsets. A standalone
CPU front-end harness passed all 41 scripted menu assertions. A timed input
check also reached the intended left mirror row, and a private CPU preview
over an earlier cockpit capture confirmed the panel placement. This verifies
the overlay only. The paired local preview contained a single generated
cockpit with three reflectors and travel available in all four directions.
The in-game daylight, night, damage, fallback, camera and trace comparisons
remain pending. No game files or captures are included here.

## Fitted fleet audit

Measure each privately fitted cockpit against its paired exterior, with
the current runtime and camera defaults. Check every allowed seat setting,
the bounds of head motion, near clipping, the projected visible reflector
areas and the independent outgoing mirror ray limits. Verify the fitted
control masks follow the actual car including the centred cockpit with no
interior reflector. Check every available row from a paused menu. Keep the
baseline and generated files intact. Record CPU evidence privately under
`work/259/20261218_161423/`. No rendering or game launch is needed.

The roof peak used for the generic seat estimate is ahead of the driver
in three fitted cars. All ten rearward steps then collapse to the same
position. Use the fitted shoulder plane as a second reference, retaining
the current travel cap and a reserve for head motion. The passenger-side
mirror in the six offset cockpits also lies outside the default 16:9 view.
Some sight lines cross a pillar, so turning towards it alone is insufficient.
While a mirror control is focused during pause, frame the measured glass
from the unchanged eye and bring the near plane just in front of it. Keep
the real reflected ray, the car's seating side and the saved controls.
Restore the normal view and projection at every exit from those controls.

### Results

The revised controls use the nearer shoulder and retain the existing
rearward cap. The fitted glass bounds supply the target and framing for
the selected control only. Changing targets or returning to the road
resets temporal history. The renderer uses the same temporary near plane
for projection, depth effects and the upscaler. No offsets are added to
saved settings or to the unadjusted driving camera.

The native cabin test and 51 scripted menu checks passed on the staged
runtime. All changed C++ translation units compiled. A private native
probe of the fourth and sixth combined builds measured the following
on each full grid.

- All 54 available control axes reached both limits. The centred driver
  retained the centreline at every seat height and reach. Its cockpit
  offered only its two exterior reflectors.
- All 3,087 seat combinations and 8,820 corresponding mirror previews
  passed. The preview kept the eye position and framed the requested
  glass. Returning to the driving camera reproduced the original state
  byte for byte.
- At the default 16:9 view, no body, fixed cockpit, steering or arm
  triangles entered the swept volume from the eye to the near plane.
  The check included the bounded head offsets and 441 poses sampled over
  steering and driver lean. At the sampled extremes of seat and head
  travel all 20 reflector centre lines cleared intervening bodywork during
  preview. The rays at glass vertices remained rearward at both pan and
  tilt limits.
- The sixth build also passed swapped rosters for each regular manual
  paint and the automatic-only award car. The ordinary controls were
  unchanged on exit, with no simulation steps in the audit.

The private incremental runtime patch is `259-fit.patch` in the audit
folder. It passed an application check against the assembled runtime.
Reverse application checks confirmed both the runtime and the README
instructions in the integration tree. Both repository path checks passed.
These CPU checks do not cover the appearance of damaged mirrors, night
lighting, temporal upscaling or reflections on the GPU. Those checks
remain part of the integrated visual review.
