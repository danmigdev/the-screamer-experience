# Keep the visible front tread on the road (#255)

The front presentation adjustment leaves the original steering and suspension
poses untouched. In a private CPU replay of the archived poses, a bank seam
crossed one shifted lower shoulder where the physical wheel had missed it.
The existing road-height convention checks the two axial limits and middle
around the bottom of the tread. The wider diagnostic cylinder can reach
farther through a slope change than the rounded shoulder itself.

Measure the shifted outer edge against the same local track surface. Share a
small bounded vertical correction between tyre and hub at presentation time.
Do not edit recorded transforms, wheel dimensions, replay data, steering,
rigid contacts, smoke, the solver, other models or generation. Keep the
calculation deterministic and independent of previous frames. Require a
nearby road and leave a tyre over a gap or clear of the surface alone.

Test with invented flat, banked and stepped surfaces, airborne and unsupported
wheels, mirrored steering sides, unpaired and older wheels, history on a
camera cut and unchanged original transforms. Independently re-evaluate the
displayed positions on archived race and impact poses. Check both the lower
tread vertices and the existing diagnostic cylinder against the unchanged
road tolerance. Retain all game-derived measurements privately.

## Implementation and evidence

Use the bottom of the outer tread and two symmetric pairs on the lower arc.
Their spacing follows the existing diagnostic and the generated round shoulder.
These are at most five read-only grid lookups per shifted front assembly,
with no allocation, no scanning of the full track and no previous-frame
dependency. A missing support under the wheel ends the probe. The effect
fades as a surface recedes between five and ten percent of a tyre radius,
so airborne tyres and unrelated levels do not follow the track.

The 1.8 mm allowance is a presentation choice below the existing 2 mm road
diagnostic threshold. A 3.5 mm cap limits vertical movement at sharp seams.
All branch decisions and both the current and previous draw adjustments
remain independent of the suspension solver.

The offline CPU check used all archived front poses. The independent
surface interpolation reproduced the physical diagnostic within 0.016 mm.
Only 75 of 49,216 displayed front poses required a lift. The largest
correction was 3.237 mm. The resulting maximum diagnostic depth was
1.801 mm, and the maximum sampled rounded tread depth was 1.714 mm.
The bank, seam, local lip, airborne and paired hub checks passed in
the integrated native tyre support suite. The first display pass
reached 1.8003 mm on the square support envelope. The separate turn
plan records the subsequent car-to-car check and correction.
