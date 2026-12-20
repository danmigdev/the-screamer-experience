# Open stadium for Destruction (#301)

## Goal and observation

This arena is an original design. The existing course loader can retain the
local cars without their circuit. The renderer already has procedural
colour, surface and crowd patterns and world-space floodlights. The
collision builder can take a subrange of exactly the mesh the camera
sees, and needs explicit coverage of the ground, including the centre.
No imported art or game-derived geometry is needed for the venue.

## Design

Append an open circular stadium centred on the world origin. The first
range contains the flat driving surface and the inner faces of the wall.
Outside that range, frame the sight line with repeating spectator tiers,
vomitories, safety rails, a cantilevered roof and floodlights. Keep an
identifiable rhythm and contrast around the rim so movement, approach
speed and the distance to the barrier are legible at driver height.
All paint is on the surface, and the stands stay outside the playable
disc. Use the existing crowd animation convention and fixture lights.

## Checks

Use CPU checks to inspect the generated indexed geometry, support and
wall probes around the whole rim, range isolation from preceding car
meshes, deterministic output, crowd data, light aim and material usage.
The integrated preview must also check car and camera clearance, both
lighting conditions, duel and full-field starts, wrecks against the wall
and a private clip. Keep the tests separate from the release runtime.

## Local results

The MSVC C++17 CPU test passed at /W4 and /O2. The complete venue has
120,880 triangles and 24 lamps. All 720 rays reached the inside wall
within one centimetre of its inradius. The 23,040 radial positions had
level support under the tyre. The 1,440 box placements distinguished
clearance from contact around the full perimeter. A second build matched
the vertices, indices and texels byte for byte. Omitting the optional
texture atlas left all positions and indices unchanged. Day and night
motion, camera and damage evidence belong to the integrated run.

## Orientation follow-up

The private start and collision views show the intended clear lanes,
but the repeated blue and orange terraces look similar after a spin.
Add four double-digit sector signs above the roof and coordinate them
with a strip on the rear wall above the last row of seats. Preserve
the spectator mesh, sight lines across the floor, clocks, lights and
collision range. Check all four signs face inward and their digits can
be read from the centre without looking through the canopy.

The revised venue passed the same native checks, with 121,568 triangles
in total. All eighty digit triangles face inward and clear the sight
line over the front roof edge from the centre. The accent stripe sits
above the highest spectator row. The existing crowd pose, driving
surface and lights are unchanged.

## Trackside review

The initial arena views show a large plain field and a perimeter that
lacks scale. Develop original printed advertising, fencing, high light
banks, painted competition markings and convincing rubber wear. Keep
the centre, spectator sight lines, moving crowd and physical boundaries.
Make the same spectator primitive available to the combat circuits.
Verify native geometry, materials and the unchanged contact stream
before the integration views.

The MSVC C++17 fixture passed at warning level four with warnings treated
as errors. The revised stadium has 131,438 triangles and the original 24
working fixtures. The tests now check four original board prints,
inward-facing placement, elevated light banks, flush stencils and the
untextured fallback. All 19,008 ordered collision indices and their
referenced positions and normals matched byte for byte before and after.
The SHA-256 over these little-endian 32-bit records was
`4e681d67065e0c90c902ee262f50b7db6edff637c886801057a046bddf793158`.
The shared spectator and trackside helpers append visual geometry only.
