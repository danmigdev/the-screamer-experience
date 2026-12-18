# Wall contacts and rebound timing (#65)

## Goal

The [driving audit](20261217_204022_classic_differences.md) compared
two possible responses to simultaneous front and rear wall contacts
on invented geometry. The [impact study](20261217_234206_tumble_impact.md)
measured two separate speed changes before a tumble. These changes
alone do not establish which corners touched a wall. Check whether
the original observations discriminate between the two contact
rules. Follow up the measured difference in rebound durations.

## Method

Use the existing private recordings and generated driving data.
Check the resolution limits of the radar fit against the expected
change in position at a dual contact. Look for large, distinguishable
examples on the existing routes. Inspect the displayed clock and
the car pose at successive landings independently. Count repeated
native frames when measuring elapsed time. Compare intervals at more
than one display cadence, including the fast original trials in the
[timing study](20261217_225910_tumble_measurement.md).

## Checks

Compare candidate timing models across independent recordings. Test
the classic model on invented data, and retain the current rule if
the observations are inconclusive. Keep private captures, course
data, traces and diagnostics out of the repository. Any implementation
change requires a separate decision and trace comparisons.

## Clock readings

Use the first visible lift and four returns to level from the timing
study. These body marks come from the picture. For a separate clock
readout, group the light pixels in the elapsed time field into digit
shapes, distinguishing the narrow 1 from the separator. Read the
seconds and hundredths at each mark. The low resolution field spans
rows 56 to 60 and the high resolution one spans rows 134 to 145, counting
from zero. The first column of times omits minutes. The four intervals
are in hundredths of a second.

| Trial | Clock readings | Intervals |
| --- | --- | --- |
| Low 3 | 04.43, 05.45, 05.89, 06.09, 06.19 | 102, 44, 20, 10 |
| Low 4 | 04.55, 05.55, 05.99, 06.19, 06.29 | 100, 44, 20, 10 |
| Low 5 | 04.55, 05.55, 05.99, 06.19, 06.29 | 100, 44, 20, 10 |
| R2, earlier | 56.87, 57.90, 58.46, 58.81, 59.08 | 103, 56, 35, 27 |
| R2, later | 04.56, 05.51, 06.00, 06.32, 06.52 | 95, 49, 32, 20 |
| secondC | 44.28, 45.23, 45.79, 46.07, 46.28 | 95, 56, 28, 21 |
| T1 | 21.72, 22.79, 23.32, 23.68, 23.93 | 107, 53, 36, 25 |
| T4 | 51.11, 52.21, 52.74, 53.13, 53.46 | 110, 53, 39, 33 |

All three runs near 50 updates/s have the same three rebound intervals.
The slower runs vary substantially, including on the game's own clock.
Display and pose can change at different points in one capture frame.
A level pose is only a proxy for the step of ground contact. These
pictures do not establish an exact wheel height or the moment the
driver regains control.

## Decision and prediction

Use the fast runs as the reference for the fixed 50 Hz classic step.
Retain the first flight and the existing easing into a level pose.
Under constant gravity, flight time is proportional to launch speed
for a return to the same height. Use the first rebound divided by
the median first flight as an effective bounce factor, 0.44 / 1.00.
This is a fit to visible behaviour. The game's actual coefficient is
unknown. Do not reproduce the longer delays at low update rates.

Check the remaining two rebounds without fitting more parameters.
With the existing gravity and collision at the first step reaching
ground, 0.40 predicts 50, 20, 8 and 4 steps. The new ratio predicts
50, 22, 10 and 5, for 1.74 s of tumbling. Check each landing as
well as the total, full rotation, peak height, wall and ceiling
clearance, held controls during flight and recovery on landing.
Keep the separate wall loss, takeoff loss and crash trigger unchanged.

## Simultaneous wall contacts

Repeat the impact study's radar alignment with fixed and fitted
scale. Use the same initial pose for the two fits. Compare the
resulting positions by Euclidean distance. Include the eight impact
frames in its table, the two checks R15 and R16, Low 1 and 2, F5 at
1377 and 1491, F7 at 1360 and T7 at 1817, 1822, 2446, 2451, 2456
and 3981. All indices include repeated native frames.

| Original capture | Samples | Smallest change | Median | Largest change |
| --- | ---: | ---: | ---: | ---: |
| 640 by 480 | 16 | 0.64 m | 2.05 m | 4.30 m |
| 320 by 200 | 5 | 1.76 m | 1.90 m | 5.56 m |

This measures sensitivity to the radar fit. The actual position
error is unknown. A particularly clear example is the [reverse
tunnel exit](20261217_224722_reverse_wall_ends.md) in T7. At frame
3981 the nearest segment to the front proxy changes when fitting
the scale. One segment predicts 37 on the dashboard and the other
314. The fall from 340 to 36 favours the first angle. It does not
show which corners touched or how the car was pushed clear.

For comparison I logged each step with multiple off-road corner
probes in a private diagnostic build. For the same pre-push pose,
compare the longest correction vector with the largest absolute
component on each axis, keeping each component's sign. This only
compares course wall lines, before the additional check against
rendered geometry.

| Solo drives | Runs | Steps with multiple corrections |
| --- | ---: | --- |
| Autopilot, all layouts for 85 s each | 12 | 0 |
| Full throttle from the countdown, no steering, all layouts for 42 s each | 12 | 2, both front probes on the third course reversed |
| The five crash inputs in the impact study | 5 | 4, both right probes while tumbling in the 8.42 and 8.50 s runs |
| The five controls in that study | 5 | 0 |

All six steps gave the same correction to within 0.1 mm. On the
invented bevel the rules differ by 37 to 40 mm along the road in
both mirrored setups. That difference is much smaller than the
variation in fitted positions in the original recordings. There
is no reliable way to attribute the visible movement in those
contacts to one of the two rules. Retain the deeper correction
pending maintainer acceptance of this uncertainty.

## Regression results

The release build passed. All 519 native classic driving checks
passed. The core gave 50, 22, 10 and 5 steps with the original peak
height of 750 units. The turned box stayed clear of the wall and
floor and finished at 1.74 s. Under a 3 m ceiling with a 60 Hz
presentation it remained clear and finished at 1.75 s.

Repeat the ten scripts from the impact study against the baseline
at `7366014` and the candidate. All ten candidate body checks passed.
All five crashes changed from 82 to 87 steps. Ignoring the host
clock column, the first changed race trace field was height in
every case, 51 classic steps after the impact. This is the first
step up after landing. The matched 8.65 s input still gave 194, 49,
30 and 25 on the dashboard at the same four landmarks used in the
impact study. The original finished the tumble at 27 to 29 with
slightly different approaches.

The five controls kept byte-identical binary physics traces.
Their race CSVs matched after removing only the host clock.

| Control | Frames | Physics SHA-256 prefix |
| --- | ---: | --- |
| Straight acceleration and braking | 961 | `ab8eb91ca35c57d0` |
| Right wall scrape | 1,021 | `e65d111e87b1971e` |
| Third course | 1,201 | `b33ec09466cdc850` |
| Third reversed | 4,741 | `7c75ba5f7cb0035f` |
| Sixth reversed | 4,081 | `1b627ca26d39f768` |
