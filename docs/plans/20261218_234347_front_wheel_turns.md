# Keep the front wheel sweep within the collision footprint (#255)

## Observation

The approved straight-ahead fit passed the five physical contact checks.
A second recording using the displayed wheel transforms reported convex
outline overlap in a banked race pass and a side-on impact. The peaks
were 27.41 mm and 44.25 mm. All wall, footprint and road checks passed.
These outline diagnostics project the vehicle and its wheels onto a
plane. They do not measure a three-dimensional intersection directly.

## Design

Keep the approved fit at rest. Compute the lateral support of the
steered tyre and rim using the same cylinder and rim allowance as the
existing collision box. Use only the space remaining inside the
original model's footprint, independently on each side. Never change
the physical transform, the footprint or the reported contact depths.
Retain the roll and road limits, including on recorded ghosts.

## Verification

Test a banked synthetic car with a deliberately asymmetric footprint,
a straight wheel, intermediate steering and full lock. Repeat the
five physical and five visible traces, including the original arch
witnesses, the newly reported side contact and the bank transition.
Keep the original tolerances. Match the stationary camera and check
a moving exterior and cockpit view. Keep the failed diagnostic locally.

## Integrated checks

Steering consumed some of the unused width under the unsteered panel.
The fitted pair now moves outward only within the smaller of the two
limits, one for roll and the other for steering. The tyre and rim have
the same additional displacement. Both wheels keep the full requested
shift at rest. The synthetic bank, asymmetric sides, both steering
directions, zero motion at a cut and the previous-frame transform
passed with the other native suites.

A race, rear impact, wall strike, perpendicular impact and sideswipe
each ran twice using the same build and locally generated preview.
All five physical records matched the archived controls byte for byte.
Across 98,432 wheel poses the displayed traces recorded zero outline,
box or wall penetration for the fitted cars. Maximum road depth stayed
below 1.801 mm in the conservative tread check. The original turn failure
is retained locally with the successful repeat. Forward and reverse
reference drives also retained all 721 position records each, excluding
the host clock, and identical physics traces.

The independent audit matched 89,086 wheel poses to existing geometry
and position records exactly. It remeasured the other 9,346. The
smallest gaps from the tyres to the body were 13.45, 13.86, 24.73
and 21.93 mm, rounded down, starting at the front left. Solid cylinders
enclosing the hubs cleared the body at every spin angle by at least
1 mm. The rounded lower tread samples reached at most 0.975 mm into
the road. All 32,990 level front poses kept their original heights.

At all 18 flagged positions from the previous build the projected
outlines separated. The smallest measured gap was 17.29 mm in the
race and 28.02 mm on the perpendicular impact. The earlier overlap
included a real tyre-to-panel crossing. At the same race frame the
two visible surfaces are now 42.14 mm apart.
