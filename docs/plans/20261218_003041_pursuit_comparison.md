# Check the pursuit speed against a moving player (#36)

## Goal and evidence

The [earlier controls](20261217_203821_original_opponent_pace.md)
suggest a pursuer can hold about 72 m/s on the first circuit under A
and B. A rival ahead of the same player moves more slowly. The
[parked controls](20261217_233223_rival_crossings.md) show that
traffic can change the order even on a straight.

## Method

Use the supplied original footage and the [observation
procedure](../MEASURING_THE_ORIGINAL.md). Locate separate radar
markers on the same straight with a player at speed. Measure changes
in gap between successive clock readings, allowing for the moving
camera. Treat a merged or clipped marker as an interruption. If
further sessions are needed use a disposable profile on an isolated
desktop with the same car, controls and video settings. Check the
source hashes after closing.

Compare against the same section and mode in the current engine
using the generated content. Test the earlier pursuit range before
drawing conclusions about a switch in speed. Distinguish an observed
pass from a threshold and a speed limit from an achieved speed. If a
timing or order differs, establish what can be repeated before
considering adjustments. Keep local research and captures private.

## Initial observations

The earlier private observation session for #36 recorded C and B on
the first forward layout. The visual driver selected the third entry
in the car row, an automatic, under fixed DOSBox timing. This follow-up
uses both of those recordings and repeats the earlier A analysis.

## Verification plan

Continue the earlier private C and B sessions from this plan. Repeat
the stationary comparisons and [full races](20261217_204022_opponent_motion.md)
on the current main build with the same generated driving files. Check
all five difficulty files and all twelve layouts, the original 5 percent
flying lap tolerance and the 72 +/- 4 m/s pursuit range. Compare the
leading intervals separately from laps where the player interferes.
Record cases without an identifiable original rival separately. Verify
the earlier A and B comparisons before adding any new evidence.

## Following a moving player

Use the [previous radar method](20261217_203821_original_opponent_pace.md)
on the first forward circuit. Sample every second frame of a 640 by
480 AVI at 70.007141 Hz, retaining distinct HUD times. Exclude clock
readings differing by more than 0.2 s from the median offset against
video time. Track a separate blue marker eight pixels wide and nine
or ten high in the middle two seconds of each four-second excerpt.
The centre stays between x78 and x82 throughout each measurement.
Integrate player speed by the trapezoidal rule. Subtract the change
in radar y divided by 0.45 and fit the slope against the race clock.

| Trial | AVI frames | Clock s | Player km/h | Dot y | Samples | Clock fit m/s | Video fit m/s |
| --- | --- | --- | --- | --- | ---: | ---: | ---: |
| raceA1 | 2870 to 3006 | 31.04 to 32.97 | 336 | 404 to 410 | 31 | 73.18 | 73.20 |
| raceB2 | 5172 to 5306 | 64.09 to 66.02 | 336 | 420 to 428 | 33 | 73.08 | 73.04 |
| raceC2 | 4802 to 4936 | 59.09 to 61.01 | 267 to 323 | 426 to 422 | 31 | 74.06 | 74.05 |

The root mean square residuals are 1.14, 1.21 and 1.03 m. The
corresponding four-second fits give 73.09, 73.17 and 74.81 m/s.
The dot moves away in A and B and closes on the slower player in C.
The C interval includes a bend, so treat it as a longitudinal estimate.

In the release engine, start the same automatic entry in tenth
under autopilot. Sample the nine rivals at 60 Hz. Select a trailing
car on a straight with a steady speed for two seconds and a radar
offset within ten horizontal pixels. Count starters from one. The
engine times below are from green. The player drives differently,
so compare pursuit speeds in similar conditions. These runs cannot
match a particular rival across games by paint or exact gap.

| Setting | Starter | Engine s | Player km/h | Follower m/s |
| --- | ---: | --- | --- | ---: |
| A | 4 | 44 to 46 | 244 to 295 | 71.74 |
| B | 6 | 43 to 45 | 241 to 292 | 70.18 |
| C | 8 | 25.5 to 27.5 | 251 to 295 | 76.43 |

The A and B readings meet the preselected 68 to 76 m/s range.
C provides an independent check, with a 2.37 m/s difference.
It had no prior absolute target. The measurements support sustained
pursuit faster than ordinary flying pace. They leave the exact
trigger and the response at every gap unresolved. Keep the existing
fit and the [passing correction](20261217_233223_rival_crossings.md).

The private comparison starts the three original excerpts at AVI
frames 2800, 5100 and 4732. The circle identifies the measured dot.
The other side uses a CPU preview of the candidate's chase scene
with a schematic gap from the headless run, without the game's HUD,
lighting or glass effects. All 3,240 opponent samples in the rendered
frames match the headless positions, speed, path distance, length
and lateral offset. The comparison decoded all 360 frames at 30 fps.

## Flying laps on the other layouts

Repeat the default B control on the ten layouts without a prior filmed
time. Start ordinary play from a fresh profile with the first car.
Use shortcut row 5 to stop the countdown and rows 2 or 7 to reach
the forward or reversed courses. Leave the player parked. Keep
DOSBox 0.74-3 at 110000 fixed cycles, with no skipped frames.

Count the first returning marker with at least two blue pixels on
radar row 398 between columns 72 and 92. This excludes the parallel
road visible on the fifth course in both directions. Check the
passing cars against the video and time the first two returns.
Compare with the release engine leader's second lap measured on
its own line, using the same stationary control. The engine leader
at both returns was the second starter on reversed courses 1 and 6
and the first starter elsewhere. Percentages use unrounded times.

| Course | Original AVI frames | Original s | Engine s | Difference |
| --- | --- | ---: | ---: | ---: |
| Forward 3 | 4774, 8958 | 59.77 | 60.07 | +0.50% |
| Forward 4 | 4618, 8690 | 58.17 | 58.22 | +0.09% |
| Forward 5 | 8574, 16556 | 114.02 | 114.53 | +0.45% |
| Forward 6 | 5562, 10564 | 71.45 | 71.70 | +0.35% |
| Reversed 1 | 3010, 5456 | 34.94 | 35.02 | +0.22% |
| Reversed 2 | 4420, 8236 | 54.51 | 54.65 | +0.26% |
| Reversed 3 | 4653, 8752 | 58.55 | 59.33 | +1.34% |
| Reversed 4 | 4639, 8697 | 57.97 | 58.15 | +0.32% |
| Reversed 5 | 8527, 16470 | 113.46 | 113.92 | +0.40% |
| Reversed 6 | 5610, 10640 | 71.85 | 71.53 | -0.44% |

Two paints pass close together on reversed 1, 4 and 6. Treat those
as field timings. In particular the first starter on reversed 6 took
75.27 s in the engine, 4.76 percent above the filmed leading interval.
On the other seven layouts the same blue paint is clear on both
returns. All ten intervals meet the original five percent tolerance.
The [five previous comparisons](20261217_204022_opponent_motion.md)
also remain within one percent. This gives a filmed pace comparison
on each layout at B and three additional settings on forward 1.
The other combinations have completion and contact checks only.
The ordinary menu does not offer file D.

Both moving recordings and all ten new controls verified the private
desktop, process exit, desktop closure, all 53 unchanged source
hashes and contiguous video packet timestamps. Raw evidence stays
in the private workspace.

## Full race verification

Repeat the [three-lap checks](20261217_204022_opponent_motion.md)
with the installed driving data on main. Run the entire field in
ordinary classic mode in all twelve layouts and all five difficulty
files twice, once against the parked player and once with autopilot.
Stop when all nine opponents have completed three path lengths.
Count consecutive frames below 2 m/s after four seconds and frames
continuously touching a wall at 60 Hz. The limits are 180 and 15.

| Player | Rival finishes | Rival laps | Longest slow spell | Longest wall contact | Wall frames |
| --- | ---: | ---: | ---: | ---: | ---: |
| Parked | 540 | 1620 | 16 | 1 | 11 |
| Autopilot | 540 | 1620 | 133 | 4 | 63 |

No grid blocked and no opponent stayed stuck or ground along a wall.
All 540 moving summaries and the eight earlier parked controls
reproduce the previous passing checks. Repeat all 60 moving tests
on the joint release candidate including the #65 rebound change.
All 59,070 comparable rows match main, including player telemetry,
leader samples and the nine summaries per race. Exclude the wall
clock epoch and road model build duration. Those controls alone did not expose a need to change the code.
The [extended comparison](20261218_094006_pace_above_unity.md) found
a difference on one layout at a higher speed. It supersedes the
baseline intervals on that layout.
