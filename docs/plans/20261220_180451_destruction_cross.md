# Destruction figure-eight course (#305)

## Goal and scope

Design an original closed circuit with a level crossing, an open sight
line at both approaches and directional markings that identify each
exit. No original race, vehicle data, championship or career changes.

## Design

Build the road, vertical barriers, markings, structures and night lamps
with the arena mesh primitives. Keep the physical floor and walls in
one range. Give each loop a distinct silhouette and use matching
approach and exit colours through the intersection. Use a two-column
starting grid that rotates entrants and checks their actual footprints.

The shared course API supplies the next legal gate, a directional crossing
test, a speed-dependent AI target and fractional progress for the score
module. Each approach has its own ordered gate. A driver entering the
wrong loop cannot silently advance to the next lap. The shared API also
supports a branch between equivalent checkpoints on a later course.

## Verification

Exercise the two approaches, complete and reverse laps, wrong turns,
close finishes, grid positions and physical wall and tyre support using
invented bodies in a CPU-only harness. Check the generated draw range,
atlas append, lighting and collision bounds. Native views, wreck recovery,
full matches, cockpit legibility and player approval remain integration
checks.

## Initial CPU evidence

The winding check exposed reversed road frames at the ends of the
arcs. Correcting both right vectors restored continuous shoulders and
forward crossings. The rebuilt MSVC test passed at warning level four
with warnings treated as errors. It counted 24 gates, 20,578 triangles
and 30 floodlight fixtures. It checked the atlas prefix, every triangle's
orientation, collision-world registration, road and tyre support at five
lateral offsets, clear rays across both approaches and a physical
barrier at the visible road edge. Two legal laps classified a one-tick
finish correctly. All two-to-ten-car grid sizes and rotations fitted.
The offset rays test room to dodge a wreck. They do not simulate a
moving wreck or establish opponent recovery in a live race.

## Pending gate recovery

The review found that a driver beyond an uncredited gate still received
a target on the next leg. Guide the driver back along the expected road
to the approach side. Resume normal lookahead for a forward crossing
through the opening. The player hint and opponents use this same target.
Check both crossing approaches, turns, gate order and a full grid of
invented cars with a 3.45 m half-length. Keep the existing spacing rule.

The MSVC C++17 CPU suite passed with /W4 /WX. Across all 24 gates it
checked targets from outside the opening on both sides of the plane,
on the line and beyond the centre. The return movement earned no gate,
and following the next target crossed forward through the opening.
All ten long cars fit within the straight with at least 0.4 m between
rows. The guidance check uses positions rather than a handling simulation.

## Motorsport venue pass

The local chase views show a bare, dark horizon on the orange loop and
a uniform green sheet behind the barriers. The owner's regular cockpit
view has layered trackside fencing, spectators, signage and trees. Use
that density and scale as the reference for original artwork.

Keep the physical strip sequence, wheel support and guide paths intact.
After the physical range add paint, rubber, kerbs, barrier panels and
catch fencing on both courses. Preserve the 256-row asphalt allocation
and leave the ground to each venue so the valley on #306 stays visible.
Give the crossing its own mottled park surface, industrial skyline with
lit windows and aviation beacons, foliage and busy tiered grandstands.
Use the shared stadium spectators. Keep new scenery outside the sight
lines across the central junction. Re-run both native course suites
at /W4 /WX, checking atlas fallback, winding, separation from physics,
grid, guidance, lighting and collision coverage. Native visual approval
remains separate.

The two standalone C++17 suites passed at /W4 /WX after the update.
The first crossing build caught a twisted face near the narrow tips
of the tree crowns. Tapering the variation with each ring's radius
restored consistent winding. Final meshes contained 83,132 triangles
for the crossing and 75,142 for the split circuit, with 30 and 50
floodlights respectively. The crossing test verified its grass,
illuminated skyline, occupied stands, chequered line, sign rectangles,
preserved atlas prefix and matching untextured topology. Both courses
retained the original physical strip construction, passed the wall
and tyre queries, grid fixtures and missed-gate checks. Native motion,
draw cost and visibility in both lighting conditions still need review.

## Tree crowns and city depth

The first native day views revealed solid angular crowns above straight
poles and a regularly spaced ring of similar grey towers. Give trees
forking branches and irregular leaf silhouettes using local cutout
textures. Break the skyline into overlapping layers of low industrial
buildings, recessed office blocks and taller glazed buildings with
distinct rooflines and lit windows. Preserve all physical surfaces,
fixtures, stands, grid and guide paths. Verify foliage coverage, atlas
limits, winding and the two CPU suites before the next native view.

Both standalone suites passed with /W4 /WX. Crossing now has 95,226
triangles, 24 gates and 30 fixtures. The two cutout sheets occupy 128
additional atlas rows. The tests verified a mix of opaque leaves and
clear gaps on each sheet, bounded material rectangles, triangle winding
and equivalent atlas-free topology. The lighting, silhouettes and
performance of the new foliage still need the paired driving views.
