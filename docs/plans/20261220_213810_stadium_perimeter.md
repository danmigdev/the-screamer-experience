# Stadium perimeter paint (#301)

## Report and measurement

The player sees artifacts on the asphalt by the stadium wall. The two
colours of the perimeter kerb use the road's own depth at every vertex.
Other painted bands use a separate depth layer. Inspect the same stretch
on the way to the grid and under camera motion, including near the wall.

## Design

Apply the established first paint layer to the kerb, leaving the shared
rail and sign colours alone. Check other flush marks for overlap. Preserve
the road and barrier triangles, tyre support, wall contacts and the other
arenas. This artwork is original to Destruction.

## Verification

Add a native check on the generated geometry, run it against the earlier
and corrected meshes, then compare actual gameplay frames and fixed-seed
event logs. Keep private captures outside the source tree.

## Reproduction and correction

A chase recording shows alternating gaps under the trackside boards as
the camera approaches the kerb. The entire two-colour strip shares the
floor's depth. Check all three vertices of every flush decorative triangle,
including solid paint and stencils. The old geometry failed exactly
384 times, matching two triangles on each of 192 panels. The corrected
mesh has zero failures for 131,438 triangles. Only the local paint pattern
changed. The existing collision and tyre probes and the other eleven
Destruction test groups passed.

## Visual check

Compare 201 frames at 1280 by 720 with the same ten-car start, orbit,
seed and lighting. At 2.38 seconds the old view shows isolated tips of
orange and cream under the boards. The new view shows a continuous
strip through the turn. All thirteen native suites passed. The private
evidence includes the paired video and contact logs.
