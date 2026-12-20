# Destruction split and merge course (#306)

## Goal and scope

Build a separate original circuit with a visible choice between a
sweeping outer route and two tighter inner turns. Both rejoin before a
shared braking zone. Use the #305 course interface, #304 scoring inputs
and arena geometry primitives. No changes to the standard championships,
driving traces, product packaging or content recipes.

## Design

Widen the approach and converge the exits over a drivable common apron.
A physical island separates the two roads. Match gate ordinals across
the branches and measure fractional progress on the nearest centreline.
Use a seeded route when approaching the divide and retain the actual
branch after commitment. Keep either road wide enough for a stopped car
and a passing line. Colour the route edges and overhead structures so
the decision is visible from the cockpit. Use a hydroelectric plant
and animated spillways as landmarks, with floodlights at night.

## Verification

Use standalone MSVC CPU checks for both legal paths, checkpoint order,
reversing, shortcut attempts, AI guidance, clearance on both routes,
wall fidelity, the starting grid and atlas and draw ranges. Compare
centreline lengths and expected speed limits. Full speed, collisions,
recovery after a pile-up, lighting, animation and route use by real
opponents require separate native match checks.

## Initial CPU evidence

The standalone MSVC C++17 test passed at warning level four with warnings
treated as errors. It counted 29 gates, 33,254 triangles and 50 light
fixtures. The outside centreline through the separated section measured
162.13 metres. The inside line measured 160.14 metres. Capping the speed
at 31 m/s and limiting corner speed using 18 m/s² lateral acceleration
gave nominal section times of 5.23 and 5.70 seconds respectively. These
are geometric estimates without braking or traffic.

Two simulated crossing sequences exchanged roads on lap two. Both
completed the ordered checkpoints. Reverse crossings, a skipped gate
and a passage through the gap between the routes were rejected. The AI
guide picked either road at the approach, increased lookahead at speed
and followed the actual lane after commitment. The collision world
registered the full physical mesh. Road height and tyre support passed
on the centreline and either passing lane of each section. The median
and outside walls at the middle matched their visible edges to a
centimetre. Both aprons allowed a lateral pass. The test also checked
the atlas prefix, untextured fallback, water materials and every
triangle's winding. It did not launch a renderer.

## Landscape review

The initial split and return views showed a flat green plane ending in
repeated distant buildings. Build an original hydroelectric valley around
the spillway and transmission line. Vary the exposed bedrock, soil and
vegetation over irregular foothills. Use a turbine hall, industrial
pipework and a surge tower as distinct landmarks at speed. Keep distant
slopes outside the road and machinery and place the infield below the
driving surface. Preserve the existing road and wall indices, positions,
normals, gates, guidance, waterfall and lighting. Re-run the CPU fixtures,
compare the ordered physical geometry against the earlier build and
verify that new materials support textured and fallback rendering.

The revised MSVC C++17 fixture passed at warning level four with warnings
treated as errors. It counted 53,652 triangles, the same 29 gates and
50 fixtures, and the same two section distances and nominal timings.
It checked the new terrain range, directional skyline coverage, clearance
of the paved loop, atlas placement, untextured fallback and winding. A
private CPU comparison of all 8,892 ordered collision indices with their
referenced positions and normals matched byte for byte before and after.
The SHA-256 of those little-endian 32-bit records was
`4ed64bd1f3b174a76dbf9e3139c55874895ad70e9b56810046b9389aa73dd905`.
The new views and per-step driving traces remain integration checks.

## Pending gate recovery

Verify that the shared guidance correction for #305 returns to the
approach side on the actual branch even when the original route choice
was the other one. Check either winding road and ten invented cars
with a 3.45 m half-length on the starting straight.

The MSVC C++17 CPU suite passed with /W4 /WX. For all four separated
checkpoints it simulated a missed opening on each road, seeding the
opposite route. All eight targets stayed on the actual road's approach
side. The return earned no gate, and the next target gave a forward
crossing. The ten long cars fitted within the straight. Opponent driving
after a real collision remains a separate integration check.

## Valley refinement

The local chase views near the fork and surge tower show abrupt triangular
shading on the slopes, repeated high ridges and sparse, regular cones.
The earlier eight-metre terrain grid assigned a single normal to each
triangle and introduced independent height noise at each corner.
Use smoothly interpolated contours, shared slope normals, finer spacing,
weathered rock and grass transitions and irregular groups of trees.
Keep the playable surface, path, waterfall, fixtures and machinery
unchanged. Check that the CPU suites still pass with the same course
layout, winding, terrain clearance, atlas budget and fallback rendering.

The revised four-metre grid shares normals from neighbouring heights.
The change preserves the mineral tile size and adds slope-dependent
grass, strata and mixed woodland. The MSVC /W4 /WX crossing and split
tests passed, including the shared-normal counts and winding checks.
The split mesh now has 169,788 triangles including scenery, 29 gates
and 50 fixtures. Both paths retained their measured lengths. The CPU
probe repeated all 8,892 physical index, position and normal records
and reproduced the original SHA-256 above. The denser trees and hills
need a native review for visual quality and frame cost.
