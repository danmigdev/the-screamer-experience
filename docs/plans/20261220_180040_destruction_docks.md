# Dockyard ring for Destruction (#302)

## Goal and observation

Design an original dockyard around an open, flat starting disc. The
stadium builder already provides a clockwise disc, barrier, beams and
the renderer's procedural material interface. The arena controller and
AI need a shared account of solid cover and a predictable open area
for every radial approach, including a trailing camera.

## Design

Keep the inner sixty metres clear. Place four parallel stacks tangent
to the perimeter on the cardinal axes. Derive their visible lower box
faces and AI extents from one table. Leave an outer bypass wider than
two wrecks end to end and open cross passages on both ends. Exclude
the cranes, waterside equipment, mooring hardware and water from the
contact range. Use continuous high-contrast quay barriers, original
steel and slab textures, animated dock pennants and real work lights.

## Checks

Build a native CPU fixture for the actual generated geometry. Check
uniform starts, the inner lanes and outer bypass, the first wall along
each route, box contacts along both faces and the ends of each stack,
the water boundary and deterministic materials. The integration review
will check the driver view, programmed chases, debris, recovery and both
lighting conditions separately. No game assets or installed files change.

## Local results

The MSVC C++17 CPU fixture passed with 11,972 triangles and sixteen
work lights. It sampled all duel and ten-car approaches, both ends of
each island and three circumferential routes at 720 angles. Each of the
sixteen cover faces met the expected ray and footprint tests. The
water boundary stayed within fourteen millimetres of its nominal radius.
The geometry and material generators repeated their indices and texels.
These are geometric clearance checks. Timed pursuit and damaged cars
still need the integrated session.

## Trackside review

The first night views show broad flat surfaces. Add original printed
signage and quay structures, a more distinctive competition floor with
weathered paint, perimeter fencing and visible grouped work lights.
Keep the water edge, cover boxes and pathfinding unchanged. Recheck
lighting, materials, routes and the physical mesh using CPU fixtures.

The revised MSVC C++17 fixture passed at warning level four with warnings
treated as errors. It counted 21,990 triangles and sixteen fixtures and
confirmed that the beams reach both the apron and the inner lanes. New
checks cover ship lights, inward-facing boards, stencils, texture bounds
and untextured fallback. All 19,308 ordered collision indices, referenced
positions and normals matched byte for byte before and after. The SHA-256
over these little-endian 32-bit records was
`c98de9f079a4e1d8a50d24616494bb82303961f754d5593e959dec0244c152ca`.
The visible night result still requires an integrated view.
