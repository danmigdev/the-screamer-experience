# Timing on the second and third laps (#65)

## Goal

Check whether the faster later laps in the
[driving model study](20261202_213634_s1_classic_driving_model.md)
persist in the current classic model. Distinguish shared steering
logic from identical input and measure the variation in the comparison.

## Method and checks

Use the privately retained black-box observations from the original,
including the [later lap audit](20261217_204022_classic_differences.md).
Check the timing reference, grid, traffic and input available for each
run. Repeat the historical steering procedure headlessly on the first
forward course where the recordings allow. Compare crossing intervals
and wall hits at the same landmarks and repeat with a control. Report
any limitations for the maintainer. Keep private recordings, scripts,
generated data and traces out of the repository. No engine changes.

## Original, first forward circuit

Use the [normal race from #132](20261217_133205_original_prop_observations.md),
trial `full01`, 640 × 480 at 70.007141 Hz. This run began in tenth place
with the first car, automatic gears and the fifth menu shortcut to stop
the countdown. Counting from frame zero, the green lamp first lit at
260. The lap numeral changed at 3529 and 5941. The finish banner first
appeared at 8289. This gives **34.454 s** and **33.539 s** for laps two
and three, subject to the delay of a screen update at either end.

The opening requests held the accelerator, pressed Right from 0.266
to about 0.816 s and Left from 1.906 to about 2.556 s after detection
of green. The rest of the steering came from radar screenshots. Match
the decoded RGB of each screenshot to its first occurrence in the AVI
and subtract frame 260. All 1,205 screenshots from 35 through 1239
matched. The first request to change steering from radar feedback
came from frame 555, about 4.21 s after green. The key reached the game
some time after that picture. The exact delay is unknown.

I replayed the requested opening times and the 219 subsequent changes
in a headless Normal race on `7366014`, with the same starting slot.
The first large HUD drop in the original was 44 to 8 km/h between
frames 456 and 457, about 2.81 s after green, just after the rail
sound in #132. The remaster's speed display dropped from 58 to 30 km/h
at about 2.98 s. This divergence precedes the radar corrections.
Adding 70 ms to every radar correction as a sensitivity check still
left the car short of the line when the Windows checkpoint clock
expired at 15 s. The Windows tests did not freeze the clock. Neither
replay measures the later laps on the original trajectory.

## Repeating the feedback test

The older comparison gave 37.62 and 37.23 s in the original, against
36.73 and 34.59 s solo in c6. That comparison shared a steering rule
across runs. The rule selects keys from each car's own heading and
position, so the input streams can differ.

For a new control, generate the reference CSV locally from the first
forward driving sidecar's direction points. Sort the triples, convert
the horizontal coordinates to original units and wrap π minus the yaw
to a signed heading. Use `--test-driver follower` with that file as
`--test-ref-points`, classic driving, difficulty B, three laps, a
six-second countdown and `--sim-only 140`. Use the race summary's
elapsed laps from the starting slot. These are command-line laps.
The original's visible laps use the course line.

| Windows build | Grid | Lap two (s) | Lap three (s) |
| --- | --- | ---: | ---: |
| v0.9.0 | Solo | 40.81 | 37.56 |
| v0.9.0 | Last of ten | 38.45 | 31.95 |
| `7366014` | Solo | 40.81 | 37.56 |
| `7366014` | Last of ten | 38.91 | 38.74 |
| `7366014` | First of ten | 29.96 | 36.15 |

The two solo builds produced identical 6,701-row step logs. Repeating
the solo and last-place runs on `7366014` reproduced both step logs
byte for byte. From last place the builds first disagreed on a recorded
opponent contact at 70.72 s, then on a steering decision at 78.08 s
and the wall contact mask at 78.78 s. The countdown can also affect
these comparisons. On `7366014` the solo driver coasted from 83.22 s
until the marker restored time at 83.82 s. From last place it coasted
from 84.57 to 85.10 s.

Changing to A in a solo control with the #65 rebound fix kept the
checkpoint clock above zero. The first difference in logged speed was
at 83.26 s, just after B stopped accelerating. Steering decisions first
differed at 88.68 s and wall contacts at 95.90 s. The later laps were
40.77 and 32.99 s. The same driver can give gaps on both sides of the
historical reference in a single run.

## Fixed keys and a timing control

Take the 612 changes of steering in the solo B step log. For each
change find the first trace frame carrying that step. Put the key
transition halfway between the preceding two frames so it is held
when input is polled for that frame. Hold the accelerator throughout
the countdown. Replace the test driver with this `--input-script`.

All 8,401 frames reproduced the follower's trace exactly after removing
the first column (host wall time). SHA-256 including the header and
using LF after each row was
`5fe240ff769fd15b8c9886e4453fc27b8e7bcf94e7c6ae3d19c81bfd55875f65`.

Change only the start of the first steering press on lap two, from
step 2403 to 2402 or 2404. Keep its release and all later keys fixed.

| Press | Speed at 52 s (km/h) | Lateral offset at 52 s (m) | Speed at 56 s (km/h) | Cumulative wall hits at 56 s |
| --- | ---: | ---: | ---: | ---: |
| One step early | 285 | −3.4 | 81 | 12 |
| As recorded | 285 | +0.7 | 101 | 11 |
| One step late | 285 | +4.7 | 190 | 11 |

Both shifted runs timed out on lap two. The later keys still aimed
for the original route. One 20 ms difference was enough to make
that route unsuitable.

## Regression and recommendation

With the [rebound fix](20261218_090426_wall_contact_cadence.md), the
three B follower runs reproduced the step logs of `7366014` byte for
byte. None triggered a tumble. The same three runs and the Normal
reconstruction reproduced every trace field except host wall time.
All body checks passed.

I recommend accepting the remaining variation without a global pace
adjustment. The earlier estimate of laps two and three being faster
by a fixed amount did not recur consistently. The original and Windows
runs diverged too early to establish equality for identical inputs.
A stronger comparison would require matching the route, contacts,
clock and effective key timing through both line crossings.
