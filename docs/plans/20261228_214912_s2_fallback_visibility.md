# #360 | Keep both colours visible on a shared fallback marker

## Goal and observation

On the generic map without HUD art, rivals are drawn first as smaller
opaque squares. The larger followed marker hides a rival completely
when the projected centres coincide. An invented crossing exercises
that case in either travel direction. A separate offscreen check using
the project HUD shader reproduced the loss at 640 by 480 and 1920
by 1080. The issue concerns the existing generic fallback.

## Design

Keep the projection, marker dimensions, position and draw order.
After the followed square, restore the intersecting part of each
rival within an inset. Keep a solid outer border and the exact centre
in the followed colour. Keep a separate rival unchanged and show
no inset if the followed position is invalid. All rivals use the
same colour. Overlap communicates presence rather than a count.
Leave the art-backed HUD, timing and simulation unchanged.

## Verification

Run the native HUD tests and check coincident, separated and partial
coverage, invalid coordinates, changed focus and a shrinking roster.
Compare before and after with isolated offscreen marker draws at
both viewport sizes. Check representative starts, midpoints, late
turns, wraps and finishes. Verify the release build and the command
line trace. Keep private captures and position data outside the
repository. Independent landmark and readability review remain open.

## Results

The HUD test reproduced loss of the followed marker when the first
version of the outline fell between pixel centres at 320 by 180.
Keep the existing solid square if the outline would be thinner than
one pixel. Added nearest-sample tests at 320 by 180 and 320 by 240,
in addition to checks of the inner and outer colours at 640 by 480
and 1920 by 1080. All the targeted tests passed.

A private Direct3D 11 WARP probe used the HUD shader, a solid texel
and separate colour identifiers. The first draw used the old boxes
and the second used the new helper. Check each pair separately and
the entire four-car layer on saved CPU traces from all 12 layouts.
At each size 30 of 36 isolated rival draws were fully hidden by
the followed square at the opening tick. All 36 retained pixels
after the change. Nine of 12 four-car openings lost the rival colour
entirely before the change. All 12 now showed both colours.

The two passes over 344 sampled groups per size matched. The first
racing sample is also part of a series sampled once a second.
The sampled midpoints, late turns, intermediate lap wraps and
finishes did not change. These samples concern recorded positions
and a late bend estimate. They do not identify original timing
planes, distinguish multiple cars sharing a colour or verify
readability in a live window.

The release build passed. Both sample-pack command line runs matched
the release trace with SHA-256
`337e023d14f31f9689b0ec166ab2d47d0fcc0e3f9b60ac5cbdcda2f69e992d48`.
