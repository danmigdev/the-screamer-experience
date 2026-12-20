# Banked quarry bowl for Destruction (#303)

## Goal and observation

Build an original quarry with a common flat impact floor and a banked
outer route. The engine's triangle-based support queries interpolate
floor height, and the shared radial grid supplies identical approach
distances. Use the same geometry for the visible slope and all contacts.

## Design

Use a continuous radial profile with zero slope at centre and at the
crest. Sample the curve in concentric strips with a small angular chord
error. Give every driver an equivalent downhill approach. Put terraced
rock cuts and animated industrial equipment beyond a conspicuous safety
barrier. Retain the renderer's real light falloff and a restrained mineral
palette so the cars, rim and central floor stay readable in both looks.

## Quarry surface review

The first native day views showed broad bands of flat colour at the
skyline and repeating ripples on the approach. Replace the regular
strata with fractured faces, staggered shelves and angular spurs.
Vary the local rock colour with exposure and weathering. Use granular
dust, larger mineral patches and worn lines around the bank instead of
restarting a complete wave texture on each metre. Keep the existing
contact triangles, bank normals, wall, lighting and moving belt. Recheck
the native support and access tests and compare the old and new contact
positions and topology. Inspect the result in the integration build.

The next native day views showed isolated pointed peaks around the
entire bowl. The same small offset accumulated six times in each
vertical column. Define the overall skyline independently using broad,
flat-topped buttresses and recessed faces. Apply local erosion separately
to each bench. Keep the gravel, wear and contact geometry intact. Check
the steepest adjacent skyline change as well as the existing regressions.

## Checks

Inspect seam continuity, maximum gradient and changes of gradient using
the actual indexed mesh and the native surface and tyre queries. Rotate
the samples around the bowl, check support for different wheel sizes,
wall alignment, symmetry between approaches and deterministic generation.
Driving, debris settlement, cameras, recovery and day and night views
remain separate integration checks.

## Local results

The MSVC C++17 CPU fixture passed with 24,168 triangles and eighteen
lights. The native reader found the original sixteen-frame belt sequence.
At 96 angles and half-metre radial spacing, maximum measured gradient was
0.18737 and the largest change between samples was 0.01627. The two
invented tyre sizes stayed within 0.061 mm of nominal support. The
continuous profile differed from the sampled triangles by up to 2.100 mm.
Use triangle heights for exact contacts. Duel and ten-car approaches
were uniformly downhill to the common floor. No driving session was run
as part of the standalone geometry check.

The revised terrain passed the same checks with 25,704 triangles and
eighteen lights. The CPU fixture also checks the texture extent,
individual face normals, vertical rock faces, shelves and colour
variation. A private before and after comparison read all 58,176 ordered
collision indices and each referenced position and normal as little-endian
32-bit values. The sequences matched byte for byte with SHA-256
`24f738ed7824c1bca2c878e076d0827d54e8db135f94789e8e80da7501be1d8e`.

The second revision retained that digest, triangle count and lighting.
The highest point in each angular column now differs from its nearest
neighbours by at most 2.66 m, including the wrap. The outer crest ranges
from 92.43 m to 136.80 m from the centre. The CPU suite passed with
these additional skyline checks and the same contact measurements.

## Installed view review

The latest chase frames show dark triangular patches across otherwise
bright cliffs. The same shots show little activity behind the rail and
a uniform surface on the approach. Rework the visible cuts as connected
beds with gradual changes of slope across adjacent sections. Keep real
face normals and direct lighting. Add fractured stone layers, rough gravel,
quarry equipment, safety fencing, event scenery and sparse vegetation
outside the driving envelope. Keep the collision mesh, lights and animated
conveyor intact, including the fallback when the atlas is full.

Recheck the private contact digest, the MSVC synthetic suite with warnings
as errors, crest continuity and the change in face angles across the
diagonal of a cut. Compare triangle and atlas budgets. Verify the rendered
result separately in an integrated build.

The original mesh failed the new diagonal check with a minimum normal
dot product of 0.792031, a bend of 37.6 degrees. The revised mesh uses a
common drilling angle along each cut and a steady fall across the shelf.
The minimum dot product rose to 0.999527 and the largest bend fell to
1.8 degrees. The crest step is now 2.07 m. The revised site adds two
pairs of aggregate bins, three hydraulic excavators, trestle bracing,
safety rails, flags, chevron boards and stands of conifers. Granular
aggregate and mineral bands use the existing texture space.

The standalone C++17 suite passed with MSVC warnings treated as errors.
It counted 45,208 triangles and 18 lights. The original 58,176 collision
indices with their referenced positions and normals retained the digest
above. Maximum gradient, step and support errors are unchanged. The
standalone checks cover geometry and materials. Day and night views
still need review in the integrated executable.
