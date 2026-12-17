# Original opponent pace and passing for #36

## Goal

Measure race pace, line choice, passing, gap response and contacts
on the original. Identify repeatable timing targets and the limits
of each observation. Keep a separate record of rivals in normal
races and championship outcomes.

## Method

Start with existing private captures of ordinary starts, moving
packs and finishes. Follow the same identifiable car by its paint
and starting slot. Compare consecutive crossings of one landmark
or radar line and compare the race clock at the same events.
Check successive order, changes of line, player distance, setting
and circuit. Use the same camera and repeat trials from the same
state where possible. Record occluded crossings and discontinuities.
Separate what the pictures show from candidate behaviour for tests.

## Evidence and checks

Follow the [original observation procedure](../MEASURING_THE_ORIGINAL.md).
Use only observed native pictures, sound or timing. Any additional
sessions use disposable copies on a verified isolated desktop with
standard controls and built-in captures. Verify process exit,
desktop closure and source hashes. Keep all raw evidence private.
This plan records measurements. Engine implementation and matched
race tests belong to a separate step.

## Stationary controls

Use the high resolution edition under DOSBox 0.74-3, fixed
110000 cycles, no frame skip and the default chase camera.
Capture the original's 640 by 480 video at 70.007141 Hz.
Start normal play with the first car, first forward circuit
and three laps. Use the fifth menu shortcut to stop the
countdown. Leave the car in tenth without using the pedals
or steering. Change the difficulty on the options page for
each new run. Use the sixth shortcut for the additional
difficulty. The player stays at rest on the grid.

Use the leading edge of each returning marker on radar row 398
in native pixels. Record the first frame with at least two
blue marker pixels on that row. The line is behind the red
player marker and clear of it. Follow the first car through the
close pass to check its paint against the
[grid observations](20261217_202443_original_opponent_grid.md).
The numbers below are zero-based AVI frames. They measure two
full laps from three successive crossings per session. The
first lap from the starting light includes the launch and the
grid offset and is excluded.

| Private trial | Crossings | First interval in s | Second interval in s |
|---|---|---|---|
| idleA1 | 3186, 5795, 8407 | 37.27 | 37.31 |
| idleA2 | 3187, 5795, 8408 | 37.25 | 37.32 |
| idleA3 | 3191, 5800, 8413 | 37.27 | 37.32 |
| idleB1 | 2941, 5368, 7796 | 34.67 | 34.68 |
| idleC1 | 2577, 4736, 6895 | 30.84 | 30.84 |
| idleE1 | 2095, 3897, 5696 | 25.74 | 25.70 |

The three independent A sessions give a median of 37.29 s across
six intervals with a range of 37.25 to 37.32 s. The same leading
paint passed on the left of the player in each of the fifteen
ordinary observations. In the extra difficulty run
all visible bodies were the bonus model, so those timings
identify the leaders by order alone. The number of video frames can exceed
the number of new pictures. Allow several frames of uncertainty
at a crossing. Do not treat centisecond differences as significant.

Use the same leading edge at two more rows, 424 and 335. At the
default radar zoom a 400-line picture has 0.375 pixels per metre
in the [HUD](../../src/Overlay.cpp). Apply the 480/400 vertical
stretch for 0.45 native pixels per metre. The 89 native pixels
between crossings represent about 198 m of forward displacement.
For each trial these are the elapsed frames at the three passes,
and the resulting estimates of longitudinal speed.

| Trial | Frame counts | Speeds in m/s | Median in m/s |
|---|---|---|---|
| idleA1 | 259, 256, 256 | 53.46, 54.09, 54.09 | 54.09 |
| idleB1 | 238, 241, 236 | 58.18, 57.45, 58.67 | 58.18 |
| idleC1 | 217, 215, 212 | 63.81, 64.40, 65.31 | 64.40 |
| idleE1 | 180, 180, 180 | 76.92, 76.92, 76.92 | 76.92 |

The medians are consistent within 2 percent of the corresponding
first-row maximum speeds from the locally generated files.
The [starting measurements](20261203_215011_s1_front_inc3b_sounds_options.md)
already report agreement with the separate acceleration rows.
For a simple cross-check, sample the second spline by distance
and sum each step divided by the product of first-row maximum
speed and nearest marker pace. The first-circuit predictions
are within 2 percent of all four observed leader lap times.
This tests the aggregate pace. It does not resolve exactly
where each new marker applies or how braking starts.

## Changes of order

The sixth starter on this circuit has a higher top speed than
the fourth and fifth in the A rows. Follow their three paints
through each return, counting starters from one. All three
independent launches showed the same sequence. These frames
identify the bodies after the radar crossings.

| Return | Passing order by slot | idleA1 and idleA2 | idleA3 |
|---|---|---|---|
| First | 4, 5, 6 | 3479, 3562, 3599 | 3484, 3567, 3604 |
| Second | 4, 6, 5 | 6172, 6189, 6252 | 6177, 6194, 6257 |
| Third | 6, 4, 5 | 8778, 8871, 8934 | 8783, 8876, 8939 |

Slots 4 and 6 pass on the right, slot 5 on the left. The
sixth starter gets past both an opposite-side rival and a
rival seen using the same side at the grid. The camera cannot
show where else on the lap they changed order or whether they
changed lane to do so. The recording supports the resulting
order. It leaves the trigger distance and steering rule open.

The last pair varied. In idleA1 slot 9 returned before slot 8
on the second pass (7300 and 8176). In idleA2 slot 8 came
first (7030 and 7300) and in idleA3 it did too (7035 and
7305). The cause of the delay in idleA1 was out of view.

## Second circuit control

The earlier [pass01 trial](20261217_133205_original_prop_observations.md)
uses the second forward circuit, default difficulty, original
timer shortcut and first car. Accelerate then brake to a stop by
the cone row. Use the same row 398 criterion and identify each
paint again as it passes. The recording ends during the second
return. The leading four have two visible crossings each.

| Starting position | First crossing | Second crossing | Elapsed s |
|---|---|---|---|
| 1 | 4488 | 8286 | 54.25 |
| 2 | 4543 | 8364 | 54.58 |
| 3 | 4617 | 8477 | 55.14 |
| 4 | 4704 | 8621 | 55.95 |

The first-row lap prediction above is within 1 percent here.
The cone row survives the opponents' passage, consistent with
the independent observations in #132.

## Following the moving player

For raceA1 select the first ordinary difficulty, same circuit
and third choice on the car row with no menu shortcuts. Hold
the accelerator on the grid, use the radar for steering and
ease off for the turns. Capture both video and native screenshots.
The race ended with the player first in 89.50 s. For an independent
default-difficulty comparison use full01 from #132, with the
first player choice and the fifth shortcut.

Measure a single blue marker while it stays on the straight part
of the radar, within ten horizontal pixels of the player. Keep
complete, separate dots and count a repeated race-clock reading
once. Integrate the displayed player speed over successive clock
readings with the [speedometer conversion](../../src/ScreamerScene.cpp).
Subtract the increase in marker centre y divided by 0.45.
Fit the resulting rival distance against time by least squares.
Repeat with video time to check the clock. Exclude positions
clipped by the player or merged with another dot.

| Private AVI | Used frames | Clock seconds | Player km/h | Dot y | Samples | Rival m/s |
|---|---|---|---|---|---|---|
| raceA1 | 1628 to 1735 | 13.28 to 14.84 | 259 to 275 | 404 to 406 | 22 | 62.3 |
| raceA1 | 1750 to 1826 | 15.03 to 16.15 | 279 to 315 | 406 to 410 | 19 | 65.8 |
| raceA1 | 1850 to 1955 | 16.45 to 17.98 | 323 to 332 | 410 to 416 | 27 | 70.7 |
| raceA1 | 2350 to 2430 | 23.54 to 24.75 | 198 to 221 | 404 to 392 | 13 | 73.2 |
| raceA1 | 2800 to 3075 | 30.04 to 33.97 | 336 | 400 to 414 | 65 | 73.1 |
| raceA1 | 4899 to 5069 | 60.05 to 62.46 | 336 | 455 to 464 | 40 | 71.7 |
| full01, ahead | 5810 to 5923 | 71.87 to 73.51 | 340 | 362 to 376 | 30 | 61.9 |
| full01, behind | 5810 to 6069 | 71.87 to 75.59 | 340 | 401 to 419 | 63 | 71.3 |

The early raceA1 intervals include the exit of a turn and show
a rising trend. Treat them as approximate longitudinal readings.
In the slowest player interval, marker x begins and ends at 82.
The rival closes rapidly while the player accelerates out of a
slow corner. It comes alongside on the left. Position changes
from first to second at frame 2473, 25.37 s, with 235 displayed.
The rival pulls ahead briefly. The player regains first at 2620,
27.47 s, with 288 displayed. The rival stays on the left. No
abrupt contact or reversal was visible during the exchange.

In full01 the two dots are visible at the same time. The player
closes on one while the other stays much closer than it would
at the ordinary flying pace. The player goes past the car on
the left of the picture, from seventh to sixth. The next rival
behind is still fully visible. That difference and the raceA1
repass support a catch-up when following the player.

The last three raceA1 chase readings and the full01 trailing
reading give a median near 72 m/s and a range of 71.3 to
73.2 m/s. Repeating with video time gives 71.8, 73.2, 71.9
and 71.6 m/s respectively. Use 72 plus or minus 4 m/s as a
comparison target for these stretches. The margin allows for
one or two pixels over short intervals, picture cadence and
heading changes. It is an engineering tolerance. The slower
player sample shows that a pursuer can retain its speed long
enough to pass. Scaling speed instantly by a fixed fraction
of the player's current speed would miss that observation.
These trials do not identify an exact activation distance,
the independent influence of every coefficient, or a common
maximum for all cars or settings.

### Championship check

Compare the [first league trials](20261217_141422_championship_screens.md)
on circuit one with the same third player choice. In scoreParentA
the player led at a displayed 336. From PNGs 656 to 704 (30.50
to 33.38 s), the following dot moves from y396 to y407 at x80.
From 1152 to 1184 (59.97 to 62.03 s) it moves from y440 to
y448. The corresponding two-point estimates are about 72.6
and 72.4 m/s. One starts much farther back. The two samples
agree with the actively driven normal race. The following
results provide context for overall pace, with different
driving and collisions in each attempt.

| Private run | Result PNG | Race time in s | Place |
|---|---|---|---|
| scoreParentA | 1744 | 88.57 | 1 |
| scoreParentB | 1888 | 105.36 | 2 |
| scoreA | 1936 | 105.84 | 3 |
| scoreParentC | 1968 | 113.53 | 3 |

The same finishing position spans several seconds. A single
fixed finishing time for each rival would miss the changing
gaps seen during the races.

## Session checks

All six new stationary sessions and the one active session used
the protected private desktop and exited with the desktop closed.
Each of the seven post-run checks matched all 53 source hashes.
The AVI packet checks found continuous presentation timestamps.
The three repeated A sessions provide the independent passing
control. The other difficulties each have one recording and
two consecutive timed laps. The separate engine comparisons
belong to the [motion plan](20261217_204022_opponent_motion.md).
