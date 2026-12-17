# Keep a Time Attack lap at the finish (#203)

## Goal and evidence

Preserve the measured one-lap rules, grid places, opaque ghost and retry menu
described in [the Time Attack observations](20261217_132212_time_attack_retries.md).
A local engine comparison found a 39.34 s qualifying lap with 3,035 frames
that was kept when the end screen elapsed normally. Pressing Escape at
52.5 s of the session and accepting at 53.0 s lost the same recording.
Escape opens the retry prompt and pauses the end screen before its timer
can trigger the save.

## Design

On the first result frame, decide whether the run qualifies and immediately
attempt to keep it once. Share this path between the interactive and headless
loops. Pass the successful save to the front end before either route can open
the retry prompt. Keep the existing result duration and menu behaviour.
An unfinished, timed-out or slower retry leaves the ghost intact. A failed
save must never tell the retry menu to use the new lap.

## Verification

Add a generated-content regression that sends Escape during a completed
lap's result and accepts the retry. Compare the saved run with the normal
case and check that the launch uses the ghost. Retain the existing timeout,
slower run, in-race Escape and normal retry checks. The integration run will
exercise the engine and generated content. No game files or captures belong
in the repository.

## Implementation and checks

Both loops now call `S1AttackFlow::Finish` at the transition into the end
screen. A second call returns the existing result. Only the prompt depends
on the end timer. The headless check validates the saved slot and time
even when Escape opened the prompt.

The pre-fix session logs confirm the normal path saved once and the Escape
path saved zero times. Both launched the retry. The finish was at 51.5833 s
and Escape paused the result at 0.9000 s. The regression offsets its inputs
from the observed finish of the control run to tolerate lap time changes.
It checks one save, identical ghost bytes and retry arguments on both paths.
Slower, timed-out and abandoned runs now exercise the same input and output
file and compare its bytes with an untouched copy. The native ghost tests
already cover refused writes to unreadable files and newer formats.

The Python test source parsed successfully and `git diff --check` passed.
Runtime verification is part of the shared integration run.

## Integrated result

The fixed engine kept 3,035 frames in 607,752 bytes exactly once on both paths. The two files were identical to the automatic-prompt baseline. The retry loaded the lap on the opposite side and drew it on 751 frames. A separate resume drew it on 721 frames. Neither deviated from the recorded poses. In the full race test the player traces with and without the ghost matched. Slower, expired and abandoned attempts preserved the previous bytes. Forcing a failed write with a regular file as the destination's parent logged the error and the headless verifier flagged the missing file as expected. The retry remained solo with no ghost argument and the same grid place.

All ten generated-content Time Attack regressions and all 1,046 native Time Attack checks passed. The full session included the installed layout checks and the scripted special modes menus. The shared suite also passed with no tests skipped. Interactive confirmation of the early keypress by a driver is still welcome.
