# Measure gaps between loading frames (#50)

## Goal and prior behaviour

The selector shows a short stripe and appears to freeze. The car
page has a different loading picture. The [original race loading
study](20261204_013717_s1_front_inc4b_car_loading_race.md) describes
its timing and transition. Preserve the measured race hold and fade.
Treat the selector, the original's own boot, the race picture and
the replay or retry fades as separate paths.

The selector currently ends its frame loop after one loading frame.
A time-based stripe can only reflect the age of that frame. Sampled
capture file times in #39 suggest several seconds can pass before
the next frame. Those times include file I/O and omit intermediate
frames. Establish the location and duration of the wait directly
before selecting an implementation.

## Measurement and design

Use an isolated Windows profile and private desktop with the local
release sources, generated content and a silent scripted menu run.
Use a monotonic wall clock across sessions. Record presentation
times and bracket the CPU scene load, resource upload, renderer
creation, UI setup and teardown. Compare runs with and without
video recording where possible. Do not retain game content in Git.

Identify work that can proceed while the UI presents loading frames.
Keep the window and graphics context on their owning thread. Define
progress from completed operations and preserve cancellation,
session transitions and existing loading pictures. Do not extend
the wait to play an animation.

## Verification

Record the waits for selector to intro, intro to menu, car choice to
race and retry. Consider first load and repeat transitions, window
messages, progress completion and the cost of the presentation work.
Any production change needs before and after comparisons, invented
tests, full regressions and unchanged driving traces.

## Measurements on the v0.9.0 sources

Add private monotonic clock readings immediately around the swap
chain's Present call, on entry and return from each session and at
preparation stage boundaries. Buffer the readings in memory until
process exit. Match the baseline headers and objects. Keep the
platform alive across the whole script. The measurement below is
the elapsed time between the returns of consecutive Present calls.
It includes CPU and GPU waits. It does not measure monitor scanout.

Run the 640 by 400 Windows renderer on the low preset with a static
selector, no Streamline, no vertical sync, sound captured offline
and no music. Use separate disposable settings for each run. Request
an update every 1/60 s of simulation time independent of wall time.
Runs A and C present 585 frames each without recording video. In B
a private frame receiver also records all 1,100 pictures. Its input
schedule includes a retry. The other actions use the same timed
menu script in all runs. The following times are milliseconds.

| After frame count | Transition | A | B | C |
| ---: | --- | ---: | ---: | ---: |
| 31 | Selector to intro | 5274 | 4370 | 3881 |
| 136 | Intro to main page | 1419 | 1306 | 1292 |
| 349 | Car row becomes ready | 1085 | 1048 | 1061 |
| 408 | Before the race picture | 128 | 133 | 143 |
| 409 | Car page to race session | 4461 | 4449 | 4339 |
| 984 | Retry | — | 4351 | — |

The longest individual Present call was 1.56 ms. The track load
alone took 1.30 to 1.73 s in the intro, race or retry. In run C,
the 4.34 s race gap also included 386 ms in race setup, 515 ms
from lighting setup to renderer initialisation, 482 ms from pipeline
creation to geometry, 520 ms preparing the overlay and 321 ms from
effects setup to sound preparation. These are elapsed intervals
between markers, not isolated function costs. Before the selector's
first presentation, pipeline preparation took 14.37 s on run A and
about 0.4 s on C. Keep initial startup separate from the handoffs.

For the private comparison, resample B's recorded pictures at 30 Hz
using the most recently presented frame at each real time. Decoding
the resulting 20.7 s video succeeded. Ordinary fixed-step recording
alone hides the waits.

## Decision

The selector's stripe is drawn once before the outgoing loop ends.
Changing the stripe in the menu alone cannot show work completed
after that frame. Moving only the track load also leaves more than
three seconds of work in the race handoff. Preserve a presentation
path through session teardown, CPU preparation and renderer setup.
Keep window events active, split long uploads into bounded steps and
measure progress from completed work. Preserve the existing loading
art and timed fades. The appearance of normal original boot remains
to be verified. No production change is included in this measurement.

## Implementation plan

On a transition, keep a texture of the outgoing loading picture.
Use the existing presentation queue on the window thread with
independent command storage and a fence. This avoids advancing the
renderer frame number, game clock, capture or audio timeline. Keep
the measured black transitions black. The remaster's selector can
show progress during preparation before the original's intro starts.

Run the expensive construction steps on a worker one at a time,
joining each before the next consumer. Only the foreground thread
processes window messages or presents. Direct3D resource creation and
uploads on workers use the renderer's existing upload command lists.
Do not reset or resize the swap chain until the work has joined.

Use completed milestones for the filled area. Move a contrasting
highlight while the current stage is busy. Keep the two signals
distinct, finish without an artificial hold and restart for each
new scene. Cover a long task, skipped work, failure and retry,
minimisation and close, both wide and narrow screens, and the
transition on the way to car selection.

## Original boot

Record the owner's high resolution STARTH.EXE in DOSBox 0.74-3 on
a private desktop. Start the recording at a shell pause, release
Return at that pause and send no keys to the game. Count from the
first 640 by 480 frame at 70.007141 Hz. With maximum cycles the
first 106 frames were black. With 105000 cycles the first 320 were
black. Frames 106 and 320 already show the opening scene with the
publisher logo. The first full intensity component appears at frames
137 and 351 respectively. Both fades take 31 frames, about 0.443 s.

The 1.51 and 4.57 seconds of black vary with the machine. There is
no separate original progress screen to reproduce. Keep reporting
work on the selector until the intro takes over and runs its existing
fade from black. Do not insert a timed delay. Retain the original
race and replay pictures and leave deliberate black transitions
black, including the retry. The bar only covers preparation.

## What changed

Save the outgoing picture before presenting it. The window thread
uses its own command list, allocator and fence on the existing
queue. It processes messages and presents while waiting for each
worker. The next consumer runs only after its producer has finished.
A close joins the outstanding job before releasing the resources.
Direct launches without a frontend session still prepare inline.
Read the local track as one block to avoid walking it byte by byte.

The fill eases towards the weight of the last finished step. The
weights are design values informed by the timings above. They do
not predict the seconds remaining. A moving highlight indicates
activity even if the fill has caught up. Completion shows the full
bar immediately. Loading presentations advance neither the race
nor the script, audio or recording clocks.

## Timings and presentation checks

Alternate the v0.9.0 and revised builds in three pairs, reversing
order for the middle pair. Repeat the 585-frame run without video
readback using the same clock and settings as above. The table
gives medians in milliseconds. The last column is the median of
the longest interval between presents during each revised load.

| After frame | Transition | Before | Revised | Longest gap |
| ---: | --- | ---: | ---: | ---: |
| 31 | Selector to intro | 4376 | 3933 | 93 |
| 136 | Intro to main page | 1405 | 1371 | 117 |
| 349 | Car row | 1085 | 1103 | 192 |
| 408 | Before the picture | 134 | 140 | 140 |
| 409 | Race | 4992 | 4447 | 140 |

Sum those waits within each trial. The three totals were 11890,
11984 and 12907 ms before and 11500, 11582 and 12279 ms after.
The largest revised gap over all three trials was 323 ms at the
car row. The total and both long loads improved in the median.
The car row and frame before the picture were slightly slower.
Three trials on one machine cannot predict the cost on another.

For the private comparison, read back every presentation and use
the last picture available at each 30 Hz wall time. Align the two
sides at each outgoing frame. Hold the earlier finishing side
after showing the start of the next scene. Also record a replay
from the records page using a disposable profile. The 1100 normal
frames and 995 replay frames match the baseline counts. At 640 by
400 the selector, car row, race and replay showed 190, 50, 204 and
212 distinct bar rows. In each sequence the orange length never
decreased and reached 192 pixels. The race still fades out the
picture at frame 30, fades in at 60 and finishes at 90.

Synchronous readback of every loading frame and saving raw video
coincided with gaps of 1125 ms before the race and 1286 ms on the
black return from replay. The recorded race wait was 5614 ms
versus 4449 ms on the baseline. Retain those outliers in the
comparison. Repeat with loading readback disabled and only the
first simulation frame saved, retaining the input receiver.

| Transition | Before (ms) | Revised (ms) | Longest revised gap (ms) |
| --- | ---: | ---: | ---: |
| Race | 3646 | 3505 | 93 |
| Retry | 3787 | 3607 | 93 |
| Saved replay | 4955 | 4157 | 199 |
| Return from replay | 1389 | 1306 | 133 |

## Window and regression checks

The integrated release build minimised and restored during the
selector handoff and reached race frame output. Closing during
that wait stopped at 31 frames with exit code zero in 0.66 s.
An earlier cold run took 11.72 s to exit after stopping output.
A disposable index with an invalid track returned to the menu
and continued to frame 174. A separate run used Streamline with
DLAA in the menus. The main and integrated builds each reported
366 Direct3D debug messages. The first three printed in each were
the existing buffer initial state warning 1328. The summary alone
cannot identify every suppressed message.

The synthetic checks cover stage ordering, bounds, easing, activity
during long jobs, clock changes, retry and completion. Both sample
packs, 12 native suites, 502 installed checks and all 714 Python
tests passed in the joint regression. The forward and reverse solo
physics traces matched the main build byte for byte. Their SHA-256
prefixes are `26b7959ceb288eb4` and `7a74e142a224adf6`. No original
material or private recording is included.
