# Timing the original tumble (#65)

## Goal and method

A private run of the original made during the boundary study shows a
possible hard impact and tumble. Check the recording frame by frame,
including repeated frames and the position of road and body landmarks.
Measure the change in attitude and any apparent landings against the
native frame clock. Separate observations of the moving camera from
the car's own motion.

## Comparison

Compare the measured event with the existing classic model and its
synthetic hard-impact test. Repeat in this engine with matching
inputs if the recording supports that comparison. Record any limits
on speed, surface, steering or contact-angle matching. Keep changes
to the driving rules conditional on adequate behavioural evidence,
and preserve the existing trace controls.

## Tests and evidence

Keep original video and all frame extractions private. Record timings,
the measurement method and checks on invented geometry here.

## What the camera shows

The original shows four successive returns to level after a hard impact.
The first flight turns the car over. The next three tip it alternately
left and right by smaller amounts. The camera then settles back into
chase view and the speed rises again with the accelerator held.

I counted from the first visible change into the tumble pose to the
first level pose at the end of each flight. I inspected the rear edge
on both sides of the car against the road and watched the underside
and roof for the first rotation. For example, in the second R2 event
the difference in rear edge height between the right and left sides
is -1 px at frame 5422, then -29, 0, +22, -2, -14 and -1 px at frames
5453, 5457, 5475, 5479, 5490 and 5494. This distinguishes each rebound
from the camera moving toward the car. These marks give visible timing.
Wheel contact, world height and the instant control returns cannot be
read reliably from this moving view.

Frame numbers start at zero and include repeats. Durations use the
native capture rate. I also counted changes to the hundredths digits
of the total clock to estimate how often the display updated. This
is a separate measure of presentation cadence. A torn frame or a
pose held for several frames can move a mark by one display update.
Speeds below are the displayed numbers before impact, at the first
drop and as the tumble begins.

| Private trial | Start | Returns to level | Seconds | Clock changes/s | Speed sequence |
|---|---:|---|---:|---:|---|
| R2, earlier | 4818 | 4890, 4930, 4954, 4973 | 2.214 | 14.45 | 216 → 41 → 25 |
| R2, later | 5356 | 5422, 5457, 5479, 5494 | 1.971 | 18.77 | 116 → 11 → 7 |
| secondC | 3801 | 3867, 3906, 3926, 3941 | 2.000 | 20.00 | 294 → 138 → 83 |
| T1 | 2386 | 2456, 2493, 2518, 2536 | 2.143 | 14.47 | 311 → 154 → 91 |
| T4 | 4414 | 4488, 4525, 4552, 4575 | 2.300 | 16.09 | 326 → 111 → 67 |
| Low 3 | 1088 | 1159, 1190, 1204, 1211 | 1.755 | 50.14 | 194 → 56 → 33 |
| Low 4 | 1039 | 1109, 1140, 1154, 1161 | 1.741 | 49.98 | 195 → 55 → 33 |
| Low 5 | 1097 | 1167, 1198, 1212, 1219 | 1.741 | 49.98 | 196 → 57 → 34 |

The first five observations are from existing 640 × 480 captures at
70.007141 frames/s. R2 is Time Attack on the third course reversed.
The second event follows a brief left input and a long unsteered run
under power. T4 is a cliff impact after a tunnel on the sixth course
reversed. The slow clock updates and longer later flights made a second
measurement at higher presentation cadence worthwhile.

For the last three trials I ran the original in 320 × 200 mode at
70.086303 capture frames/s on a private desktop. DOSBox 0.74-3 used
125000, 165000 and 125000 fixed cycles respectively. Start a new Time
Attack on the first course with the first car, automatic gears and
near chase. Hold Up from the countdown. Hold Right for 6.5 s starting
under the first bridge and keep Up held. The first run used a timed
turn. For the repeats I triggered Right at the first sampled speed of
at least 175, observed at 175 and 176. The car strikes the right side
as it exits the bridge. All three original runs exited with the source
files unchanged. Two earlier, later-turn trials only scraped the wall.

At roughly 50 clock changes per second the four flights take 50–51,
22, 10 and 5 display updates. The speed at the fourth return is 28,
27 and 29 respectively. The three trials agree within one update.

## Release comparison and limits

I replayed that approach in v0.9.0 with a six-second countdown, one
lap, no opponents and the same car and view. Five scripted right turns
at 8.42, 8.50, 8.65, 8.75 and 9.00 race seconds all produced a tumble.
The speed at the first nonzero steering input ranged from 171 to 182.
Pre-impact readings of 189–200 fell directly to 114–120, then to
98–104 on the last tumbling step.

The 8.65 s input also ran with rendering for 1,210 frames at 640 × 400.
It first steered at 176 and hit the right wall by the bridge exit,
turn sign and building seen in the original. The trace shows 194 → 116
at 9.683 s and 100 at 11.333 s on leaving the crash view. The older
c7 open-road test with a 9.0 s turn and no countdown still gives the
documented 9.90–11.55 s event. Both runs spend 82 simulation steps
in the tumble.

The classic driving suite passed all 482 checks. Its synthetic tumble
lands after 50, 20, 8 and 4 steps at 50 Hz, or 1.64 s in total. The
first flight agrees with the fast original captures. The three later
flights together are about 0.10 s shorter. The pose tests also cover
clearance from the road, wall and ceiling and easing level just before
landing, a deliberate difference recorded in the c7 plan.

In all eight original events the second speed drop leaves approximately
60% of the intermediate reading. In the engine a crash replaces the
ordinary wall response and keeps 60% of the incoming speed. As a check,
use the last pre-impact heading relative to the post-impact road heading
in the 8.65 s run (0.950 rad) as a proxy for the wall angle. Applying
the engine's ordinary speed loss first gives
`194 × (1 − 0.9 × |sin(0.950)|) ≈ 52`, then `52 × 0.60 ≈ 31`.
This is close to the observed 55–57 then 33–34. Across the five
scripted turns the same estimate gives 48–54 then 29–32.

This comparison supports testing a separate speed loss before the
tumble. It cannot identify the original wall normal, the corner that
hit first or whether two contacts occurred. A focused follow-up should
measure several approach angles on a straight wall, compare the first
drop with ordinary impacts and check the second against the intermediate
speed. Check rebound timing independently at matched clock cadence.
Cover any change with invented wall geometry, tunnel and glancing
controls, then compare unaffected command-line traces byte for byte.
This plan records the measurement only. The speed and timing differences
remain open under #65. No driving rule or test expectation changed.
