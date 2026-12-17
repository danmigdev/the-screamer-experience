# Track 3 opponent alignment (#111, #17)

## Observation

A three-lap classic NORMAL GAME with nine opponents reaches the end
screen but fails the chassis check on this circuit. At 60 Hz a 47 s
diagnostic run reproduced the same 23 live car-frames outside 250 mm
that also occur in the replay. The maximum separation is 603.8 mm for
car 5 at 33.883 s. The rear tyres at that frame are more than a metre
above the road. The diagnostic matches the first 2,821 rows of the race
trace after excluding wall time. This is a defect of the new engine's
visual suspension. The separate PRO difficulty report #38 stays open.

## Design and verification

At 32.450 s the car's heading changes by 78.84 degrees while its road
normal changes by 0.10 degrees. Spring slopes expressed in the old
axes are interpreted as a road disturbance after the turn. Test the
projection of the previous plane onto the new axes for these opponents.
Keep contact, yaw, simulation and replay inputs intact. No per-course
constants. Check an invented banked turn, the failing track 3 race and
the existing deterministic traces. Preserve the thresholds. If the
change affects simulation results, isolate it further before accepting.

## Track 5 (#113)

The same race settings on track 5 show another problem at 22.25 s.
The peak starts at 774.9 mm. Carrying the plane through a turn
reduces that to 743.7 mm with the same positions and timing.
The car straddles a steep verge after sideways contact. A wheel
requests 688 mm of upward travel. A bump stop then lifts the whole
car. Test the existing reach limit and a correction toward the fitted
wheel plane only when the sprung pose exceeds available travel.
Use the same trace and replay comparisons and preserve contact physics.

## Outcome

The initial reprojection changed three existing replay or pose
baselines. Discarded it. The final change constrains the sprung
pose only when requested wheel offsets exceed both full travel and
the bump-stop allowance including kerb rise. The native tests cover
a banked turn, a sliding verge and ordinary travel. The three-lap
runs with nine opponents now peak at 189.1 and 202.7 mm respectively.
Their 13,265 and 24,184 gameplay rows match the failing runs after
excluding wall-clock time. No threshold was changed. The eleven
existing trace comparisons including pose and replay files match.
Two old invocations on difficulties C and D now pass the body
check where the reference executable returned failure. The separate
difficulty issue #38 remains for its own acceptance tests.

## Wheel clearance follow-up

The physics audit found that a visual heave clamp can move tyres
inside raised surfaces when a car hits a verge sideways. At race
time 22.250 s car 6 had 44 of 118 front-left wheel vertices more
than 20 mm below the nearest surface. Check the existing analytic
tyre support over the full travel against the fitted road plane,
maintain the bank angle and run both original reproductions and
legacy trace comparisons again. Keep the diagnostic threshold.

## Final clearance result

The follow-up limits the spring target by the lift available to the
body, accounts for an individual loaded stop and starts the raised
contact test at the resting axle. Over the final three-lap runs the
peaks on the third and fifth circuits were 189.1 and 237.8 mm. Both
pass the existing 250 mm test. See the [audit](20261217_003709_track_audit.md)
for the remaining tyre overlap on the steepest cross-slope and for the
corrected zero-based frame references. The eleven legacy comparisons
still match, with just the two previously failing exit codes improved.
