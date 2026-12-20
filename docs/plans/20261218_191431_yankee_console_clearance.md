# Yankee centre stack clearance at the measured outlet (#154)

## Goal and observation

The original dashboard picture identifies a continuous grille. In the
driver view of the fitted cabin, the centre stack cuts into several
vertical blades near their lower edge. The overlap is present both
before and after the updated materials. A CPU check of the matching
generated cockpit projected the fascia, console and outlet triangles
at the driver eye. The face covering each triangular patch belongs to
the stack, and the affected blades straddle the plane of its lip.

## Approach

Use the geometry of the measured grille and the existing stack construction.
Keep the outlet, dashboard, lower console, gauges, original artwork, car and
camera in place. Correct only a crossing at the upper edge of a fitted
console, with no change to unrelated layouts. Reuse the fitted-cabin
eligibility guard. The generation owner will create fresh pins for any
changed generator. Earlier recipes stay unchanged.

## Verification

Exercise invented blade and console cases, including no overlap.
Check the affected model with the owner's local input in isolation.
Measure triangle contacts and foreground ownership before and after,
confirm identity and input hashes, inspect any change beyond the lip,
and compare the remaining models with their staged cockpit geometry.
Keep all local inputs, pictures and private probes outside version control.
No engine run is required for this geometry test. Integration owns the
native camera comparison and final generation checks.

## Implementation

Use the fitted builder's measured outlet face ranges. Intersect the actual
top front segment of the stack with each grille. Outboard fittings beyond
the segment and grilles lying entirely in front of it are left alone.
For a crossing, interpolate along the original taper until there is a
small seam below both the grille and the lowest driver sightline to it.
Make this change before computing the normals. Reject any fit that would
reach the next console section. The radio, climate controls and all other
sections retain their positions.

## Results

The synthetic suite passed 21 tests with one optional local test skipped,
including three new tests for the outlet. A private single-car rebuild
verified the selected original member against the wheel pivots. Input
hashes, index buffer, atlas, control geometry and camera matched. Only
six vertex positions at the top of the stack moved. Twelve vertex records
changed when the adjoining normals and shading were included.

The console intersected the measured grille in 42 triangle pairs before
the correction and none after. The minimum vertical clearance is now
3.07 mm. In the 1920 by 1080 CPU view the grille gained 1,409 visible
pixels. All altered pixels previously belonged to the centre console
and now hit either the fascia or the grille. There was no loss of view
to an instrument, mirror or road. Replaying the same fit on the other
staged outlet and centre stack sections produced no change.

Running the opt-in local test separately also found an existing passenger
door sightline problem outside the forward frame on two cars. The same
Yankee rays are blocked before and after this correction. The door fit
is being checked separately with the original visibility assertion intact.
The local comparison and input records are under
`work/154_vent/20261218_191431/`. Final integration must refresh the
generator locks, rerun the opt-in check and verify the installed view.
