# Championship front end (#30)

## Goal and evidence

Connect the championship entry points to the existing driver initials,
car row and original race path. Use the private screen and timing
observations recorded in both #136 plans. The welcome follows initials,
before the first car choice. A resume with successful races opens the
standings. Race one shows three laps and a full grid. On an abandoned
race, declining a retry returns to preparation. On expiration, declining
a retry displays the standings and loss screen. A finish goes directly
to the standings. Enter from a successful table leads to the next race
prompt and the car row. Escape on score and loss screens is ignored.

## Design

Use the #137 decision and profile to keep provisional and saved rows
separate. Reuse the S1 picture renderer and original front-end pack.
Resolve every text by its member and index. No new standalone menu
or save protocol. Limit the result override to Championship and call
the same completion path as an actual race. Keep the ordinary race
arguments and replay paths unchanged. Use only confirmed rules for
the leagues. Check later league progression and end pictures against
the observation log as the original is played.

## Verification

Run the menu model and save tests, scripted tests of each reachable
route with invented results and an installed-pack smoke test. Compare
positions and timings against #136. Record a 15 second private sample,
run the common regression including baseline traces and list open
measurement gaps before requesting review.

## Initial exercise

The release configuration compiled. All twenty synthetic front-end
tests passed. The installed index passed 54 Championship checks,
95 menu checks and 109 option checks. This covers the fresh Resume
path, focus restoration, car selection, exit before a finish, the
standings, time expiration, loss, reloading the last successful race
and a later finish off the podium. The initial league uses the
confirmed clock setting A. Later league parameters still need
independent evidence.

## Video check

A first 60 fps recording found that returning from the race opened
the general backdrop. The headless script had already reached the
standings. Select the S1 backdrop before the session switch and
install the new overlay even on the first frame back. The script now
asserts the backdrop on exit. The corrected private recording uses
a normal car selection and the hidden developer results for two
finishes, showing the total grow from nine to sixteen. The review
excerpt is 900 frames, 15.000 seconds, with a matching audio stream.
The supplied game was used for originals, assets and controls only.
The displayed times for the forced finishes are invented.

## Save boundary correction

Five original launches in #136 distinguish changing the current
career from persisting the next start. Keep a session resume point
at the greeting and after each successful finish. Transfer it to the
profile when the next car is confirmed. Enter followed by Esc on
initials leaves the current championship intact. Check a process
restart both before and after the next race launch.

## League transition

Use the scoreM and scoreN observations in #136. Show the prior
league's congratulation keys between a winning table and the next
greeting and repeat that transition on Resume with an empty second
league. The two greetings and tables share the first picture.
Start league two on course one, target 46 with the B clock. Check
the transition through an empty saved table and the first race.

The focused suite now covers tying the threshold with three
thirds and three wins, the immediate retry after expiration,
the second league's first grid and returning from a full restart,
including the repeated victory screen. A synthetic fourth third
tests elimination by maximum possible total. Compare the latter
with a separate original podium trial in the screen plan.

## Live race and countdown

An unattended installed start with no forced result (natural30,
3000 frames) ran the actual clock to zero. The retry question
accepted Yes and the grid returned without another loading page.
The pre-green HUD showed the general fallback 20. The engine's
actual checkpoint clock starts at 15, and this value is already
visible at the grid in #136 before the lights change. While the
S1 clocks are active, report the existing classic start value in
the HUD until the first simulation step. Verify a second full
timeout, this time declining the retry and checking the loss table.

A second installed run (actualLoss30, 3000 frames, 60 fps) showed
15 on the stationary grid and expired at exactly 15.00 seconds
of race time. No result or driving input was supplied. Declining
the retry gave position ten, zero time and score, a 42 target and
the loss picture. Enter returned to the main page on Championship.
The menu log now identifies the championship return separately.

The comparison for #136 places five short original and engine
excerpts side by side at half speed, 720 frames in total. The
original result comes from a driven first place. The engine sample
uses a synthetic two-minute first place. The two sides demonstrate
placement of the greeting, car selection, table and next prompt.

The second victory control in #136 (scoreParentR6B) demonstrates
that the five successful rows still survive a restart at the next
league greeting. Keep the saved progress and award untouched at the
result table until the observation establishes a later save event.

## Persisting the live run

The ordinary exit and newToNormal controls in #136 established
two save events, confirmation of a car in any race and leaving
the original main menu normally. Merely switching pages, including
an ordinary visit to track selection, does not save the career.
Keep the next track visible between winning and that save. Apply
the new access permanently at either event. The third league uses
the measured 50 target with the C clock and mixed grid.

A new regression covering a league win, backing out, seeing the
new row and leaving normally caught a stale course in the combined
selector. When leaving a scheduled race, a course number above
the ordinary limit could incorrectly retain the one-course row.
Limit the measured retention to an existing reverse selection.
The release build passed 29 focused front-end tests including
a normal exit, a new process before launch, an ordinary race
saving Championship progress and an unavailable target.

A scripted progression now drives both opening leagues, checks
every launch argument, reaches the third league and follows the
scorePro3B results through the course three boundary at 23. A
synthetic second place next would leave only 48 available. The
test verifies loss and a restart at four with 23 points and five
open tracks. All 30 focused tests passed on the release build.

The third promotion from scorePro6A uses a distinct picture at
index 7 and all six text lines. The lastTrial1 restart reproduced
it before the fourth greeting on picture 3. Use a single rival,
slot one and the E clock for this schedule. The recorded expiry
still gives a tenth-place marker, as for the larger field. See
#136 for comparisons, keys and line positions.

The scripted 23 to 30 case was reproduced on the original as
scorePro4L5. Asking for an exact 50 over all six courses,
a two-car grid and an expiry with restart in the next league
brought the focused release run to 31 passing tests.

A further scripted test reproduces the third duel after a loss
and restart, including the two saved wins and a two-car grid,
as in duelRestart in #136. All 33 focused cases passed.

A separate installed run passed 211, 195, 203 and 150 checks
over the duel loss with restart, first duel runner-up, promotion
with timeout and Pro early exit. The standalone scripts for
Championship, main menu and Options passed 72, 95 and 109 checks.
A rendered promotion and two-car start were also verified.

Final standings are provisional, too. Two independent processes
after the complete score of 54 in scoreFinal6R in #136 established
five saved wins and no permanent access to the reversed layouts.
Add a full menu script test for both a loss at 52 and returning
to the previous save when a complete table has not been accepted.

scoreFinal6D establishes a single final picture on CHAMP6H,
a pair of upper and a pair of lower lines, and a return to the
main page on Enter. See the #136 measurements for ordinals and
positions. The new restart test previously failed nine out of 250
installed checks at the perfect table. With the immediate write
removed all 250 passed. Loss in the final race also passed all
247 checks. There were 35 passing focused menu cases.

After the final standings, Enter opens the victory picture and Enter returns to the main menu. The restartD, restartE and restartG controls in #136 show that the ordinary save boundary also applies here. A completed Resume after name entry opens the victory picture directly. New can start at the first welcome without removing awards. Exercise both exit paths with the 24-result script.

## Final flow verification

The three additional installed trials passed 250 checks at the main page without saving, 258 after normal exit and Resume, and 249 when reading the notice before saving. The first scripted re-entry selected Resume again because that line retains focus, matching restartG. Explicitly moving up to New verified the fresh welcome. With the earlier trials and the three standalone menu scripts this run covered 2,289 checks. All 38 focused menu tests passed.

The 15 second private victory excerpt starts with five invented wins, then forces the sixth and shows the winning table, final picture and return to the main menu. Separate recordings show the original and the engine side by side, a natural expiry, progression and the two-car start. Opponent pace is tracked separately in #36.

The installed race-end regression detected an expectation at y 120. Four frames of two first-place finishes in the #136 screen plan establish y 124. The engine already emitted 124. Correct the test to require that exact position, retaining the ordinal at 180 and time at 240, and remove the outdated estimate from the inventory. No adjustment to the simulation or to race times was needed.
