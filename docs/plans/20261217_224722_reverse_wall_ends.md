# Short wall ends in reverse (#202)

## Goal and method

The [earlier audit](20261217_202347_grass_boundaries.md) found jumps
along the reverse third and sixth circuits at the end of a verge and
at a tunnel exit. Reproduce both approaches with the released engine.
Use original-game driving observations from the same corners to
distinguish the contact with an adjacent wall from crossing the
extension of a short segment. Keep all raw evidence private.

## Design and verification

Compare midpoint and finite-segment distances on invented walls on
both sides of a junction. Any change to the driving rule needs a
demonstrated discrepancy with the original first. Preserve genuine
barrier response, the correct height layer, rough ground and
unaffected command-line traces.

## Reproduction on v0.9.0

The public Windows build with fresh CPU content reproduced both
input recordings from the audit. On each course use one car, one
lap, difficulty B and a six-second countdown. Follow the test driver
with digital braking, counting 50 Hz ticks from the countdown. On
the third reversed course at tick 3790 hold left for twelve ticks.
On the sixth reversed course at tick 3268 hold left for seven.
In both cases stay at full throttle with no brake from the override
and centre the steering after the hold. Excluding the wall clock,
all 4,741 position samples on the third course and all 4,081 on the
sixth matched the earlier runs. Both body checks passed.

For each offending probe, project the point onto every active wall,
clamp the fraction along the segment to the unit interval, and
compare distances in the horizontal plane. Use the private
pre-correction coordinates. All the table entries are measurements
in metres apart from the elapsed time in seconds.

| Reverse | Time | Distance along lap | Correction | Distance to segment selected by midpoint | Distance to closest segment |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 | 71.300 | 2667.31 | 3.908 | 3.781 | 0.696 |
| 6 | 60.850 | 2396.38 | 3.343 | 3.224 | 0.089 |

Both corrections select a short return in preference to the closer
wall. There is an important distinction. On the third course the
perpendicular foot is 0.368 m beyond the end of the selected segment.
On the sixth it lies within the short segment. Merely discarding
projections beyond endpoints cannot address both cases.

The invented junction in `TestBoundaryCorrections` now also checks
equal gaps on the road and outer sides of the short wall and a point
further along the long wall where both metrics agree. The short wall
really does need to stop a crossing at its face. All 485 checks in
the native classic driving suite passed on this branch.

## Original controls

Run a new Time Attack using the first automatic car and near chase
with the reverse courses available and the timer disabled. Take
the steering cues from the radar. Hold the accelerator from the
countdown. Compare the last stretch of the long tunnel on the sixth
reverse course. The blue boards just outside and the end of the
overhead surface mark the exit. Inspect the HUD and road motion
in the native 640 by 480 recordings at 70.007 Hz. Consecutive
video frames can show the same game update.

In private run T3 the late left input missed the wall. In T4 a
left input as the first board came into view produced an impact
against the left wall at frame 4019. The readout fell from 340 to
259, then 213 at frame 4023. In T6 the readout fell from 340 to
278 at 4036 and 240 at 4040. The roof edge and side wall were
still visible ahead in both cases. The car continued past the
exit without a second speed drop there. The readout recovered to
219 at 4049 in T4 and 257 at 4097 in T6. These are controls for
approaching the junction. They do not reproduce the first contact
in the narrow region in question.

## Sixth reverse course

Trial T7 reached the wall at the exit itself. Hold the accelerator,
briefly steer left at the sight of the first blue board and centre
the steering. The driver saw 334 before pressing left for about
0.23 host seconds. Emulated time ran slower than real time. There
was no brake input and no further steering during this contact.

| Native frame | Lap clock | Speed readout | View |
|---|---:|---:|---|
| 3980 | 44.88 | 340 | Car on the left white line, roof edge just above the horizon |
| 3981 | 44.94 | 36 | Car against the wall, roof edge much higher in the picture |
| 3986 | 45.01 | 36 | Roof no longer overhead, rear view rotated to the right |

At column 320 the first blue sky appears near row 214 before the
impact, near row 181 in the next view and at the top after that.
The low speed persists while the camera crosses the tunnel end.
In the recorded engine approach the speed falls from 49.19 to
5.85 m/s. These are different entry speeds and headings. Both
approaches show unusually severe deceleration at the wall end,
abrupt forward motion and a turn away from the wall. The nearby
contacts in T4 and T6 look very different. A private 2.2-second
comparison aligns frame 3981 with the engine correction in a CPU
projection of the recorded poses. It omits lighting, instruments
and roadside props in the engine view. The camera comparison cannot
separate the exact chassis displacement from camera movement or
establish which segment the original chose.

## Third reverse course and decision

The original trials on the third course have not isolated this
contact. The radar can keep the driver circling a roundabout. In
R5, R6 and R7 the driver took the exit and reached the bank by
the windmills. Turning towards the grass there put the car against
an earlier wall on the climb to the bridge. These are different
locations. The final trial R8 stopped when the recording harness
could no longer verify its window. The private desktop closed and
the original source digests were unchanged.

Keep the issue open. The next comparison needs to cross the bridge,
finish the right turn and reach the grass on the left before the
arch. Require a first contact at that junction rather than an
earlier scrape. The sixth-course observation gives no basis to
replace midpoint selection throughout the driving model. This
investigation changes tests only. Wall response, tunnel elevation,
rough-ground handling and race traces remain unchanged.
