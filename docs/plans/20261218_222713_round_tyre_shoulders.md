# Round the rubber shoulder (#20, #255)

## Observation

The maintainer finds the wheels too square where the tyre sidewall
meets the tread. In the exterior view on the starting grid there is
a straight band across the top of each front wheel and an abrupt
corner. The rebuilt rubber uses one flat bevel between the outer
ring and the tread. The other cars retain their supplied wheels.
The chosen Tiger wheel design and the visible hub faces must stay.

## Design

Fit a short curved shoulder inside the existing width and radius.
Derive the rounding from the sidewall height and the tread span.
Match sidewall and tread tangents, interpolate the rubber shading
through the transition and preserve the annular hub opening. Keep
the tread centre, support width and outer tread radius that the
engine uses for tyre contacts. Inspect the remaining wheel paths
before applying any changes outside this rebuilt mesh.

## Verification

Test a closed, consistently wound rubber volume, the original
wheel limits, finite unit normals through the shoulder and a
continuous transition to the tread on invented wheels. Check the
four real wheels, front and rear arches, steering and banked
support, the mirrored axles and comparison frames. Preserve the
rigid contact shell and compare headless traces. Keep the wheel
measurements and renders private.

## Shape and scope

The maintainer agreed to rounding the rubber throughout the roster
while retaining the original rims. Use a six-segment quarter-circle
with analytic normals and a continuous blend of the two rubber
colours. Keep the two existing ways of seating the rim. The Shadow
has an open centre. The other six use an inset disc behind the
spinning artwork. Curve the rubber back into the existing recess.
Only the rebuilt first-game export requests these shoulders.
The original-tyre switch and other exporters retain their paths.

The four focused tests passed, including closed edges, continuous
tangents on both sides, the hub aperture and the original disc
depth. Ran the new rubber construction with the measured tyre
dimensions of all twelve installed layouts. All 336 comparisons
retained the original span and rolling radius, finite unit normals
and the existing reverse treatment on the five backed models.
Verify the full exports as well as these isolated inputs.

The CPU export completed all 79 stages and its 357-file receipt
covered all twelve layouts. Verified the physical and art controls.
The private gallery pairs use the same fixed cameras on all seven
cars. All 28 original spinning hub faces remained in place in this
comparison. The separate Shadow wheel position follow-up preserves
the rolling radius and the shoulder construction.
