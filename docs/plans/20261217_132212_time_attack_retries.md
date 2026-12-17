# Time Attack follow-up (#33)

## Questions

What colour, transparency and car shape does a returning ghost show?
Where does the slower finish message appear? Does a slower NEW run
replace an earlier time? Which starting places follow a second success?
Does re-entering the special modes page preserve the selected row?

## Method

Use the supplied copy in disposable DOSBox 0.74-3 sessions at maximum
cycles with no frame skipping. Start a fresh profile and take native
frames before each choice, on the grid, during a pass and at the finish.
Use arrow keys and the visible radar to steer. Wait on the grid to
separate the player's car from the ghost and to vary the finishing time.
Compare the displayed clocks, positions and car shape with the preceding
run. Repeat timed comparisons three times and record uncertainties.
Check the engine against these observations with the attack suite and
scripted special mode menu before accepting changes.

## First observations

The supplied edition ran in DOSBox 0.74-3, high resolution, no skipped
frames. Rapid native PNG capture slowed the adaptive CPU clock, so
the steering trials use 110000 fixed cycles. Timings below are the
game's visible clocks. Host time between simulated key presses is
unsuitable for measuring race time here. Each comparison uses only
visible screens and disposable copies of the game and its own saves.

The first NEW run started from the left of the last pair on the grid.
On RESUME the player started on the right, with the time from the
previous finish as the displayed best. Another successful RESUME set
a faster time. The following RESUME then put the player on the left,
displaying that second time. This supports alternating slots 8 and 9
in the engine's zero-based numbering.

For the car check I selected an automatic with a different paint colour
and a prominent rear wing, then stayed still. The passing ghost on
the left had the previous car's colour, wheels and body shape. Its
body obscured the road markings and the barrier. A second trial using
the same car for both also showed opaque bodywork. These frames show
the ghost when the two cars are separated. They do not measure an
overlap transition.

Use the recorded model with normal body coverage in Screamer 1 and
keep the existing non-colliding recorded transforms. Keep the modern
time trial's translucent material. Verify the policy in the headless
run alongside the transform comparison, check menu choices and run
the native attack suite.

## Follow-up results

The table gives the visible elapsed or best time in seconds. Frame
numbers identify the native PNGs in each private session. A later
session starts with the game's own saved state from the named trial.
No save contents were read.

| Trial | Frame | Observation |
| --- | ---: | --- |
| pilot3 | 508 | The first finish took 40.21 s. |
| otherCar2 | 11, 18 | Different car selected. Previous car visible on the left. |
| ghostC | finish | A faster second run took 36.21 s. |
| otherCar3 | 9 | After the second keep, player on the left again. |
| resumeD | 611, 657 | 34.25 s finish. The next player starts on the right. |
| slowerGhost | 1050, 1085 | Slower than 34.25 s. Retry line, then same side and retained time. |
| replaceA | 630 | NEW from the 34.25 s state, 36.13 s finish, success line. |
| replaceB | 4 | RESUME in a new process after replaceA, best now 36.13 s. |

The first light pixels of both result messages occur at row 216 in
the 640 by 480 capture, corresponding to row 180 before vertical
scaling. This supports the existing placement. A slower run against
a ghost preserves it. A completed NEW run replaces it even if slower.
The two tests of opening the special modes page again with another
item selected both kept the selection. See the [mode observations](20261217_131930_special_mode_observations.md),
navigation frames 5 to 13. Times here distinguish the saved runs,
without inferring the underlying precision of the clock.

## Checks

A fresh release build passed the native attack suite, nine generated
content attack tests and sixteen front-end flow tests including
`tests/menu/s1_special.txt`. The latter covers a second successful
save and the subsequent launch. The headless comparison now checks
the coverage of each visible ghost part as well as its pose.
