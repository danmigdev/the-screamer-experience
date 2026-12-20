# Observe original cockpit status changes for #154

## Question

Which visible state does the single-speed car show before green, on launch,
under throttle, on lift and on braking? Does the indication follow forward
gear, throttle, speed or a different event? For the four dashboards with
vertical or shared gear windows, do the original pictures change at the
positions implied by the supplied artwork?

## Method

Follow the original measurement guide. Use the supplied game through
DOSBox 0.74-3, high resolution, fixed cycles and a separate writable copy
for every trial. Verify the source and desktop guards before accepting
results. Use an isolated desktop with targeted window messages only. The
bonus selection will reuse a copy of progress earned in a previous private
measurement. Other models start from a fresh copy. No live profile is used.

Keep the camera on the internal view from countdown onward. Record native
video before confirming the selection and stop after the final observed
input. Avoid hotkeys while driving because their modifiers can shift gears.
Compare the original cockpit before and after each transition using the
locally generated image candidates. Compare with a matching chase run for
the gear state where needed. Repeat trials independently. Keep the scripts,
input, frame indices, captures, positional data and file hashes in private
ignored run folders.

## Checks and reporting

Check source hashes, window ownership, exit and desktop closure for every
run. Report frame rates and image dimensions, frame timing, individual
readings, ranges, median and uncertainty. Distinguish visible changes from
inferences. Record remaining comparisons required against the candidate
build. This issue branch contains observations only.

## Single-speed cockpit

Use the first normal race on the first forward circuit, the previously
earned bonus choice and the default grid. Use 110,000 fixed DOSBox cycles
and ordinary high-resolution display. Start native video immediately
before confirming the car. Relative to confirmation, press F2 after
6.56 s, accelerate at 9.0–10.05 s, 12.2–15.1 s and 16.7–19.5 s, brake at
20–23.5 s and accelerate again at 24.3–25.9 s. End at 26.8 s. For the
matched comparison leave the chase camera unchanged. Frame numbers are
zero-based in each 640 × 480 native recording at 70.007141 Hz.

Across statusA, statusB and statusC, the complete indicator matched either
the first or second local sprite exactly in all 3,886 visible cockpit
frames. The first appeared as the pressure rose under throttle during
countdown. The second appeared after the race began, persisted through a
throttle lift and the first part of braking, then reverted to the first
after stopping. Acceleration restored the second. The three status changes
appeared at these frame numbers.

| Transition | A | B | C | Median | Range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Launch | 931 | 930 | 929 | 930 | 929–931 |
| Stop | 1549 | 1540 | 1551 | 1549 | 1540–1551 |
| Restart | 1781 | 1776 | 1779 | 1779 | 1776–1781 |

The matching chase recordings gearA, gearB and gearC displayed neutral,
first, neutral, first in that order. The gear changed at the following
frames. The speed readout first showed 4 km/h in gear and 0 at the return
to neutral in every run.

| Transition | A | B | C | Median | Range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Launch | 929 | 931 | 929 | 929 | 929–931 |
| Stop | 1543 | 1545 | 1541 | 1543 | 1541–1545 |
| Restart | 1782 | 1780 | 1770 | 1780 | 1770–1782 |

The six separate trials support using the active gear to select the
status. They rule out mirroring pedal position or pressure directly.
Because the cockpit and chase views are separate runs and the automatic
transmission engages near rest, the observations cannot independently
distinguish engagement from an equivalent movement threshold. Use the
ordinary gear input for this display and test neutral revving, coasting
in gear, braking to rest and relaunch. Check synthetic telemetry separately
to ensure a generic higher gear cannot blank the single-speed display.
All isolation, exit and original-file guards passed on all six runs.

## Manual cockpit series

Select the corresponding manual on the same circuit in a fresh profile.
Keep F2 and recording start as above. Hold the accelerator from 9.0 to
24.3 s. Tap left Alt at 12.5 s, then at 13.55 s and once per second
through 17.55 s. Tap left Ctrl at 18.55 s and once per second through
23.55 s. End after 24.8 s. Check that the display advances through each
available gear, remains at the upper and lower stops, and revisits neutral.
Compare the whole set of indicator rectangles in every visible frame.

The first five runs confirmed that the manual dashboard uses the
alternate local cockpit picture. This matters for inactive positions on
the Rising Sun. The active symbols come from the same shared sprite bank.
The Tiger uses a horizontal row of red digits. The Hammer and Rising Sun
advance down vertical rows of illuminated digits. The Panther replaces
one shared digit, and the Yankee moves a dark digit down its light strip.
Each returned to neutral. Additional taps at an endpoint had no visible
effect. The first Rising Sun run contained two transition frames whose
upper and lower scanlines matched the adjacent states. Keep them separate
from complete-state counts and use the first complete frame for timing.

All fifteen manual trials reached each available gear in order and
returned through every gear to neutral. Of 17,188 visible frames, 17,183
matched one complete state exactly. The other five were single split
frames on a vertical column. Each pixel matched an adjacent state with
one boundary between earlier and later rows. No distinct intermediate
symbol appeared. The table gives the first complete native frame in each
of A, B and C, followed by median and range.

| Model | First gear | Top gear | Return to neutral |
| --- | --- | --- | --- |
| Tiger | 913, 903, 897 (903, 897–913) | 1270, 1253, 1250 (1253, 1250–1270) | 1689, 1660, 1667 (1667, 1660–1689) |
| Hammer | 915, 915, 915 (915, 915–915) | 1269, 1268, 1268 (1268, 1268–1269) | 1682, 1688, 1688 (1688, 1682–1688) |
| Rising Sun | 915, 915, 914 (915, 914–915) | 1197, 1197, 1196 (1197, 1196–1197) | 1618, 1617, 1616 (1617, 1616–1618) |
| Panther | 914, 907, 914 (914, 907–914) | 1197, 1154, 1197 (1197, 1154–1197) | 1616, 1562, 1615 (1615, 1562–1616) |
| Yankee | 915, 907, 915 (915, 907–915) | 1197, 1189, 1198 (1197, 1189–1198) | 1619, 1608, 1619 (1619, 1608–1619) |

## Limits and handoff

The 21 sessions ran one at a time. Every session passed the private
desktop, exit, closure and unchanged source guards. Each raw video had
continuous presentation timestamps. The capture clock trailed host time
in Panther B by 0.785 s, Tiger B and C by 0.414 and 0.442 s, and Yankee B
by 0.214 s. Other differences were within 0.1 s. Use these readings for
symbol order, placement and switching states. They cannot establish
precise host input latency.

Compare the new installed cockpits against the private native neutral,
forward gear and neutral return stills. For the bonus car also compare
the grid, coasting, braking, stopped and relaunch views. Retain the
alternate cockpit for the manual choices and check the contrast in
dark and bright conditions. The engine comparison and final visual
approval remain with the integration owner.
