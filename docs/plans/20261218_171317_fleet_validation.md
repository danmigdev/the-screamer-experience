# Fleet dashboard validation (#154)

## Findings and objective

The first production scene with the switched strips and displays has all
41 gear and status states. All 27 new glyphs match the sprite atlas in
the original supply. Six patches restore the correct unlit manual strip.
At the approved default driving position a ray from the driver's actual
eye to each selected mark cleared the centred wheel for 40 of 41 states.
The last digit on a vertical strip was behind part of the steering
assembly. Comparing two pad profiles kept the same intersected triangle.
The obstruction is the tapered column at the dash. A full drive in a separate car confirmed a working LCD, including
the original glyph for each gear during a launch with live telemetry.

## Work

Preserve the accepted seats, grip and mirror fit. Evaluate clearance
at the end of the column only where the measured locations require it. Retain the
correct inactive face on manual cars. Verify the dashboard generator
independently of the wheel rendering changes. Pin a new recipe pair
before the next full run if a source changes. Keep all earlier receipts
and images local. Integrate the wheel checks and the lamp reference
correction on a private candidate built from the same reviewed changes.

## Checks and boundaries

Read back every installed lens and compare the five new display banks
with their original pixels. Test the centred wheel, turn poses, arm
reach and sight lines. Check steering, body clearance and optical effects
in the real engine including reflections. Compare the command-line
baseline for every car in both directions. Check import hashes, layout
payloads, colours, a fresh private installation, original gear behaviour,
selection and replay, and the complete native and Python suites.
Keep source review, visual review and personal certification distinct.
No publication or modification of the live game.

## First integrated results

The release configuration with wheel exclusions in secondary rays built
successfully. All twelve native test scripts, the two smoke packs and
502 prior-install menu assertions passed. The two 721-row runs matched
their reference traces and all columns after wall time in both directions.
The preceding v72 and CPU v73 source pair passed all 892 Python tests with
the local installation and original-content tests enabled.

The first new track verified all thirteen paint entries. The eight
original Tiger wheel and hub drawings and its rebuilt body before the
mirrors matched the selected version. Only cockpit metadata, geometry
and paired cockpit paint changed from the earlier fleet integration.
The stored view and controls stayed byte-identical across all cars.
All 41 gear or status centres clear the wheel. The 27 rectangular lights
match the original art byte for byte. The original source strip can still
look wrong even when physically visible. Direct comparison of a selected
round Tiger lamp with a recorded fourth gear revealed the unlit artwork
inside the lit ring. It needs the selected symbol too.

The wiper, body and arm checks found no shell escapes, deep crossings or
failed hand poses in the seven cabins. All 2,275 steering and lean poses
and 252 arm segments passed. A separate exact area check found 702
collapsed faces on static details, unchanged from the earlier build.
The standard geometry counter does not measure them. None belong to
moving parts. No zero-area-free claim is made. The final candidate needs
a further visual comparison of the Shadow outlet and Tiger symbols.
