# Screamer 2 original flow

The English DOS installation starts with a team choice and initials before
the player reaches a room with five destinations. Leaving a race has three
different outcomes depending on which destination started it.

This baseline for [#345](https://github.com/danmigdev/the-screamer-experience/issues/345)
covers 26–27 December 2026. The [approved scope](S2_SCOPE.md) is English DOS.
The observations cover one supplied installation with its matching disc
image. Other editions remain unverified. The selector is unchanged and
there was no engine comparison.
The [historical export](plans/20261129_110954_screamer2.md) describes
content. The [frozen script](../tests/menu/frozen/time_trial_s2.txt) enters
through World. Neither establishes the original's navigation.

See the [milestone decision](plans/20261227_131128_s2_flow_evidence.md#milestone-decision)
and [15-second review](images/s2-3-01-review.mp4) for the scope of this evidence.

## What was checked

Run each launcher from the installed DOS directory on a new private copy.
During the opening animation press Esc, then wait for the team emblems.
Press Enter, Esc, Enter and Enter, waiting for each screen to settle.
The expected branch was a return from initials to the same team, then entry
to the room when accepting the prefilled initials. All four launchers took
that branch. Dimensions below are native captures of the selection screens.

| Launcher in the same installation | Pixels | Scope observed |
|---|---|---|
| `STARTH.EXE` | 640 × 480 | Opening, idle, room, menus and race paths below |
| `STARTL.EXE` | 320 × 200 | Opening branch through the first room destination |
| `START65H.EXE` | 640 × 480 | Same opening branch |
| `START65L.EXE` | 640 × 400 | Same opening branch |

**Confidence.** The opening branch repeated on fresh profiles and a separate
reviewer reproduced it. The opening and idle timings have repeated readings.
Other routes are single observed traversals unless specified. An unavailable
action on one screen does not establish that a feature is missing from the
game. The tables describe screen functions in our own words.

## Repeat the observation safely

1. Follow [Measuring the original](MEASURING_THE_ORIGINAL.md) for capture
   conventions. Use an owned copy. Keep the source read-only and use a new
   directory under ignored `work/` for each run. Copy the installed DOS
   files with their supplied configuration, leave the replay directory empty
   and carry no progress from a prior run. For the relaunch checks only,
   copy the completed run's whole scratch drive, including its replays.
   Do not apply a patch or an unlock.
2. Mount just the disposable drive and a private copy of the matching CUE
   and BIN as a CD. Check that the sheet references its neighbouring image.
   Enable DOSBox secure mode after mounting. Do not mount host drives, use a
   supplied startup script or enable serial or network connections.
3. Use DOSBox 0.74-3, software display, no frame skipping, maximum cycles
   unless fixed cycles are specified below, joystick and MIDI disabled,
   and silent output. These runs used a private
   desktop and keyboard events directed only to its verified DOSBox window.
   Stop if the target window changes. No memory, executable or save-file
   inspection is needed. Leave a DOS prompt open after the game returns so
   a screen-mode switch on exit can be distinguished from an emulator closing.
4. Take native PNGs with Ctrl+F5 or start and stop an AVI with Ctrl+Alt+F5.
   Keep source media, input logs and captures private. Check the real capture
   rate, dimensions, timestamps and any mode changes before counting. Discard
   clips that miss either edge. Confirm the untouched source and close the
   private session before reusing its evidence.
5. Repeat on a second clean copy. Have another reviewer take their own
   recording, check the selected emblem on return and count the two edges
   below. Keep the menu camera under game control and do not use turbo.

## Opening and idle timing

On a fresh `STARTH.EXE` run without skipping, sampled pictures showed the
opening logos, race footage with credits, the team chooser and the opening
logos again. In a longer run the chooser appeared between two demonstrations
in different environments and returned after the second. Only the capture
hotkeys were used. This establishes order, without assigning a precise
duration to the individual credit screens.

For the timed runs, skip the opening animation with Esc. Wait for the four
emblems, start the video, wait about one second, press Enter and leave the
initials unchanged for two seconds. Stop capture for the first check. For
the second, keep recording, press Esc and leave the team screen untouched
for at least 40 seconds. No key is required to start the demonstration.
Esc during the moving race demonstration returned to the team choice.

The native video was 640 × 480 at 70.007141 frames/s. The accepted clips
had consecutive presentation timestamps. Frame indices start at zero.
Elapsed seconds are the difference in indices divided by the recorded rate.
The measurements start at visible changes, so they exclude input latency.

- **Team to initials.** Count bright pixels in the bottom strip, all columns
  and rows 430–469 inclusive, using 8-bit grey above 235. Start at the first
  frame below 75% of the original count. End at the first frame where the
  arriving ring's left edge stays unchanged through the end of the clip
  (columns 5–139, rows 300–399, compared with the last frame). The emblem
  continues rotating elsewhere. Repeat after returning with Esc.
- **Idle after backing out.** Start when the same footer count returns above
  75% of its initial team value after Esc. End on the first white flash in
  that strip, above 105% of the initial count. This includes the return
  animation. The subsequent dark interval and demo loading are excluded.

| Check | First and last frame in each clip | Frame differences | Seconds per clip | Median and range in seconds |
|---|---|---|---|---|
| Initials, three entries on one profile | 80–116, 80–116, 82–116 | 36, 36, 34 | 0.514, 0.514, 0.486 | 0.514 (0.486–0.514) |
| Initials, separate fresh profile | 81–115 | 34 | 0.486 | Single check |
| Initials, independent reviewer | 81–119 | 38 | 0.543 | Single check |
| Idle, three fresh profiles | 226–2169, 227–2152, 217–2138 | 1943, 1925, 1921 | 27.754, 27.497, 27.440 | 27.497 (27.440–27.754) |

The reviewer saw the same branch and a slightly longer animation. One
frame is about 14 ms. Maximum cycles can vary with host load. Use these
as observations specific to this configuration. Earlier
short or interrupted captures were excluded from the timing set.

### Cold start and return focus

The [28 December follow-up](plans/20261228_113807_s2_cold_intervals.md)
used separate fresh profiles. With no opening skip, the first exact
match for the resting team footer was sampled at about 96 and 94 seconds
from emulator startup. The first subsequent mismatch was sampled at
about 127 and 126 seconds respectively. Host load, sampling intervals
and capture overhead limit these observations. Keep the 27.497-second
median above specific to backing out of initials.

The [opening key comparison](plans/20261228_122042_s2_opening_keys.md)
used separate fresh profiles. At about 11 seconds, a tap of Escape
or Enter, or a single held Enter, led to the starting team footer
in all four samples on each of two profiles. The no-input control
and taps of Space, Right and Backspace showed no such match from
14 to 16.61 seconds. Both held-Escape trials lost verified window
identity before the key sequence finished. Their outcome is unknown.

Separate controls sent Right at about 96 seconds on a cold launch
and at about 12 seconds from startup on a run with Escape at 11
seconds. Each moved one place. Left, Enter and
Escape then restored the starting choice, opened initials and restored
the choice again. These working inputs leave the earliest accepted
frame unknown.

On four more profiles, skip with Escape and leave a different team
selected on each. Wait until the footer disappears and its content
changes repeatedly. Press Escape once. All four selections returned
to their previous position. Right then Left moved the choice and
restored it, including wraparound. The footer identifies the selected
position. It cannot identify the precise point in the idle sequence
where Escape was pressed. The installed engine comparison remains open.

## Navigation

Tap each key once and wait for the camera or highlight before the next
input. Confirm the intended row visually, especially on blinking choices.

| Starting point and keys | Observed destination or effect | Owner |
|---|---|---|
| Team screen, Right four times | Four distinct emblems, then the starting emblem again. Enter opens a ring of letters with three prefilled initials. Esc there restores the team choice. | #361, #362 |
| Initials, Right, Down, Right, Down, Left | Right and Left changed the highlighted letter. Down advanced the underline and copied the currently selected letter into the next position. Enter confirmed all three. Esc from the room and Enter on the same team restored the edited initials with the first position active. | #362, #363 |
| Initials, Esc twice | The first Esc returned to the team screen. The second returned to DOS. A repeat with a shell pause after the launcher confirmed the return after an earlier capture lost its window. | #361 |
| Initials, Enter without editing | The camera enters a room at the single-race machine. Right steps through league registration, a timed event, multiplayer and settings. Further Right at settings stayed there. Left moves back. | #361, #362 |
| Room, Esc | Returns to the team screen. The second profile retained its changed team after a visit to split selection. | #361, #389 |
| Room, Right four times, Enter | A nine-row page covers transmission, visual detail, laps, rival difficulty, multiplayer rivals, timed ghost, damage, music and records. Enter on the first row changed automatic to manual and another Enter restored automatic. | #363, #374 |
| Settings, Down twice, repeated Enter | Lap count cycled 3 → 5 → 10 → 1 → 3. Leaving it at one and returning to the single-race machine produced a one-lap HUD. | #363, #364 |
| Settings, Down three times, Enter twice | The single-race rival setting moved from the initial level through a higher level to a novice choice. Two clean profiles showed this sequence. | #363, #373 |
| Settings, Down eight times, Enter | A five-place records table with event, track and lap context. No times were populated and the playback action was dimmed. Esc returned to the top of settings. Another Esc returned to the room at settings. | #366, #368 |
| Room, Right three times, Enter | Three entries for local competition, network and serial play. Enter on the first produced stacked team selectors. Right changed only the upper selector. Esc returned to the three entries, then Esc to the room. No link was opened. | #389, #391 |

### Settings after a clean exit

From the top row press Down once. Each Enter changed the detail level
in place. Four presses took it from the highest level to the lowest,
then the middle, highest and lowest again. Move Down five times and
press Enter to enable damage. Down once more and Enter disabled music.
After moving Down twice and Up once, Esc to the room and Enter
reopened settings with all three changes.

Leave settings, back out through the team selector to DOS and relaunch
on a copy of that drive. Accept the same team and initials and return
to settings. All three choices persisted. Starting at the lowest detail
level, Enter three times went through the middle and highest levels
and back to the lowest. This checks visible selections only. Rendering,
collision response and sound need separate comparisons.

## Races and returns

| Mode from the first room destination | Entry with Enter on each confirmed choice | Pause and exit |
|---|---|---|
| Single race, no horizontal move | Animated interstitial, three circuit cards, rotating car choice, then automatic or manual transmission. The first choices led to a loading view with two record fields and a three-lap race. | Esc dimmed the race and showed four actions. The lap and total clocks stayed unchanged in successive captures. Down once and Enter restarted at the grid with zero clocks and a countdown. The last action returned to the animated interstitial. Esc returned to the machine. |
| League, Right once | Trophy cards, season introduction, circuit and terrain preview, car selection, then a standard setup or one of four custom slots. See the retirement test below. | Three actions appeared. Restart was absent from this pause menu. The middle action opened a disc panel over the race. Esc from the panel returned to driving. The last action counted the round and opened the standings. |
| Timed event, Right twice | Circuit preview with surface and difficulty, car, setup, then a choice between three laps and an open run. Right in the fresh circuit picker moved from England to Egypt to California and stopped there. The fixed-length choice on California led to a solo HUD with lap and timing fields. | Four actions including restart. The last returned to car selection. Esc then returned to the same circuit, the room at the timed event, and the team screen on successive presses. |
| Open timed run | On England, confirm the first car and standard setup. Press Right at the length choice and Enter. The loading view omitted the two record fields. The race showed current and best lap times, two columns of five timing rows and no fixed-lap fraction. | Esc showed the same four pause actions as the fixed-length timed event. |

### Custom setup and pause in a timed event

Choose England and the first car. Move Down from standard setup to the
first custom slot. A six-icon summary appears beside the list. Press
Enter. The action row now offers the two run lengths and a third
action for editing. Right once and Enter started an open run. In the
league the editor is one step from the race action.

1. With the car stationary, press Esc, Down twice and Enter. A disc
   panel replaced the pause list over the dimmed road. Right moved the
   highlight from the play symbol to the eject symbol. The lap clock
   stayed at 7.45 seconds. Esc went straight back to the road with the
   clock advancing. Esc and Enter on the first pause action also resumed
   driving. No disc control was activated.
2. Esc, Down three times and Enter returned to car choice. Confirm the
   car again. The first custom slot was still selected. Move Down and
   back Up, then confirm the slot. Move Right **twice** from the fixed
   length and press Enter to edit.
3. Enter on the steering icon opens a five-position panel. Right then
   Esc closed it. Reopening it showed the original middle position.
   Left and Enter selected one step below it.
4. Visit the other icons with Right, Down, Left, Down and Right. At
   each, press Enter to inspect the panel and Esc to dismiss it.
   In order these control braking, tyre pressure, tyre type, front
   suspension and rear suspension. Tyre type showed three tread choices.
   Each other panel showed five positions. From rear suspension move
   Down to the spanner and press Enter to save. The list returned
   with the lower steering value in the first slot. Down to the second
   slot showed the middle value. Up restored the first slot's lower value.
5. Reopen the editor for the first slot. Press Enter on steering,
   then Right and Enter to select the middle position. Pressing Enter
   again showed that edit. Esc closed the panel. Another Esc focused
   the exit icon and Enter
   returned to the list. The slot still showed the saved lower value.
   Successive Esc presses reached the car, circuit, room at the timed
   event, team selector and DOS.
6. Relaunch on a copy of that drive. Repeat the path to the same car.
   Down from standard setup showed the saved lower steering position
   in the first slot. Down again showed the middle position in the
   second. Back out three times, move Left to registration and enter
   the first league. The same car opened with that second slot selected.

### Timed laps and records

**Length check.** Set the lap count to one in settings. Return
to the timed event, choose England, the first car and standard setup.
The length choice still offered three laps or an open run. Enter on the
first option and hold Up. The HUD advanced from 1/3 to 2/3. The current
lap clock restarted, the total kept increasing and the best lap field
filled in. The best total remained blank. These clocks showed minutes,
seconds and hundredths. This run stopped during lap two.

**Restart during lap two.** On a separate clean profile, accept the
default settings and complete the first timed lap on England. On lap
2/3 the best lap read 2 minutes 26.71 seconds, with the best total blank.
Esc, Down once and Enter returned to the grid countdown on lap 1/3.
The current lap and total clocks both reset to zero. The same best lap
remained visible through the next start. The best total stayed blank.
Pause again on the first lap, take the last action and back out to the
room. Open settings and select three-lap timed records for England. Both
the lap and total tables were empty, with playback dimmed.

**Direct retirement during lap two.** On another clean profile, repeat
the same three-lap event. Hold Up until the HUD shows 2/3. The first
lap registered as a best of 2 minutes 23.72 seconds with no best total.
Press Esc, Down three times and Enter to leave without restarting.
Back out from the car and circuit screens and check the same records.
All five times in each table were blank and playback was dimmed.
Exit from the team screen and relaunch on a copy of that drive. Records
reopened on three-lap timed totals for England. Press Enter to check lap
times. Both tables still had blank times. In this case a completed lap
alone left no visible record, even without a restart.

**Fixed run.** On a clean profile leave the settings untouched and
repeat the same route. Hold Up through the grid countdown and keep
accelerating without steering. The first crossing populated the best
lap. The second advanced the counter to 3/3 and replaced that best lap
with a faster one. The total continued across both crossings.
At the finish a central summary showed 6 minutes 57.48 seconds overall
and 2 minutes 14.50 seconds for the lap. A five-place table followed
with that total in first place. The two actions offered another race
or an exit. This table had no playback action. Enter on the first action
started another countdown on the same circuit. Both best times were
filled in. With the car stationary, a second car drove ahead and the HUD
showed second place. The fresh run lacked that position display while
driving. The ghost option was enabled for both starts.

**Records.** Retire from the retry, back out to the room and open records
in settings. The single-race total table remained empty. From the time
field press Right and Enter twice for timed totals, then Left and Enter
for lap times. The two tables held the corresponding finish times in
first place. Playback stayed dimmed. Back on totals, Right four times
and Enter on playback left the table in place.

**Ghost control.** After leaving records, Down five times and Enter
disabled the ghost in settings. A new menu start retained both best times.
No second car or position indicator appeared in the first four seconds.

**Paired relaunch.** Copy the drive with the completed three-lap result
twice. Run both at `cycles=fixed 50000` and compare the race displays
without using these runs to measure animation timing. Choose the same
team and initials. Both copies opened with the ghost enabled. Turn it
off in one. From settings return to the room, move Left twice and enter
the timed event. Select England, the first car, standard setup and three
laps. Keep the car stationary.

Both showed the same total and best lap during loading and on the HUD.
At about 0.6 seconds on the race clock the enabled run showed second
place and a progress strip above the road. The disabled run lacked both,
including at six seconds. This confirms a display difference on matching
menu starts. The full ghost trajectory and replay accuracy remain untested.

**Open run.** After the second relaunch described below, with the ghost
disabled, return to England and choose the open run. Hold Up. The left
column filled from top to bottom. Its active row matched elapsed lap time
and earlier rows held their cumulative times. The right column was blank.
At the line the lap clock restarted, the fifth split matched the new best
lap and driving continued. The next lap showed the previous first split
on the right. Crossing that point in 30.89 seconds after a first lap
split of 29.33 showed **+1.56** in the centre and in the right column.
The next reference split appeared beneath it. Esc, Down three times and
Enter returned to the car choice. Back out twice, go to settings and
open records. From total time move Right to the event field. Enter
cycled single race, league, timed event and back to single race. For
the timed event the length changed to three laps. Both its lap and
total tables were empty after leaving this open run.

**Exit instead of retry.** On another fresh profile repeat the fixed
run without steering. The summary showed 7:25.28 overall and 2:25.74
for the lap. From the five-place table, Right and Enter returned to
car selection. Esc returned to England and Esc again to the room at
the timed event. Go Right twice to settings and open records. From
the time field, Right and Enter twice selected the timed total. Left
and Enter selected lap times. Both tables showed the corresponding
summary time in first place with playback dimmed. The results were
visible without starting a retry.

### First league failure and progression

1. At registration move Right through the trophy cards. The first four
   showed 4, 5, 6 and 6 rounds. Cards two through four were marked unavailable.
   Enter on the second stayed on that card. Return left and accept the first.
2. Advance through the introduction and preview. Accept the first car.
   Down to the first custom slot, Enter, Right and Enter opened a workshop.
   Enter on its steering icon opened a five-position choice. Esc dismissed
   the choice, then another Esc focused the exit icon. Enter returned to
   the setup list. Confirm the custom slot and choose its race action.
3. Wait until the race clock is running without moving the car. Press Esc,
   move Down twice and accept the last row. Record the ordered totals on
   the report. Press Enter to advance to the next preview, confirm the car
   and setup and retire again. The four previews in order were England,
   Egypt, California and Finland.
4. The four reports showed ordered totals of **10/6/3/0**, **20/12/6/0**,
   **30/18/9/0** and **40/21/15/0**. The player stayed fourth. Enter after
   the final report showed a failure message. Another Enter returned to the
   trophy cards with the next tier still locked. Esc returned to registration
   in the room. The totals describe this withdrawal sequence only.

### A tie after withdrawals and a relaunch

Continue from the [timed setup check](#custom-setup-and-pause-in-a-timed-event).
On the opening league car, confirm the second custom slot. Esc from
the action row and Up returned to the first slot with its saved steering
change. Press Enter twice to start. Stay stationary through the countdown
and retire as above. Keep the same car and slot for all four races.

Label the rival emblems X, Y and Z in the order of the first report of
this run. Read down the reports after each withdrawal, tracking the
emblems across rows. The player was fourth with zero points throughout.

| Report | First | Second | Third |
|---|---|---|---|
| 1 | X 10 | Y 6 | Z 3 |
| 2 | X 20 | Z 9 | Y 9 |
| 3 | X 30 | Y 15 | Z 12 |
| Final | X 33 | Z 22 | Y 21 |

At nine points Z appeared above Y despite having been below Y in the
first report. The previous order is therefore **not always retained**
when totals are equal. Compare the [two ties after completed races](#four-completed-rounds-and-two-ties).
No player tie was observed. Rivals' results varied between withdrawal
runs. Repeat the inputs to check the branch, without requiring these
particular totals.

Enter twice from the final report passed through failure and returned
to the cards. Right and Enter left the second card selected and locked.
Esc three times returned through registration and the team choice to
DOS. On **two separate copies of that same drive**, accept the team and
initials and return to registration. Both opened with the second card
still highlighted and unavailable. On one copy, Enter left it there.
Left and Enter started the first league introduction again. Enter
advanced to England. Esc from that opening preview went straight to
the cards. Compare the [confirmation after a round](#confirming-a-league-exit).

### A completed round followed by withdrawals

1. On a new profile set one lap and the novice single-race rival option.
   The effect of that rival option on a league is unknown. Enter the first
   league, accept the first car and standard setup and hold Up without
   steering. The first round on England showed a one-lap HUD.
2. The finish displayed fourth place and 2 minutes 18.79 seconds. The
   next overlay ranked four drivers with individual times and **10/6/3/0**
   points. Enter on its first action replayed the grid from trackside.
   Esc restored the table over the replay. Right and Enter opened a
   separate standings page, with those same totals, one round completed
   and three remaining.
3. Esc on the standings left them visible. Enter advanced to Egypt.
   Esc on that preview opened a two-choice confirmation to leave the
   league. The right-hand choice to stay was initially highlighted.
   Right and Enter returned to the same preview.
4. Accept the first car and standard setup, wait until the clock runs
   and retire as above. Repeat on California and Finland. The three
   subsequent standings read **20/12/6/0**, **30/18/9/0** and **40/24/12/0**.
   The fourth-place finish and three withdrawals together produced zero
   points for this player. The failure message followed and the next
   league stayed locked. The two seasons differed in other selections,
   so their different final totals do not isolate the effect of retiring.
5. In settings, select league records for one lap on England. The
   completed time appeared in both the total and lap tables. Playback
   was dimmed for lap time. On total time it replayed the grid countdown.
   Esc restored the table. Switching the circuit to Egypt showed no total
   for that withdrawal and dimmed playback.
6. Re-enter the first league. Esc at the first circuit preview went
   directly back to the trophy cards. This differed from the confirmation
   after a completed round. Reopening the first card showed the introduction.

### Four completed rounds and two ties

On a fresh profile use the initial team, unedited initials, one lap,
automatic transmission and the novice single-race rival option. Enter
the first league. Move Right twice for the third car and accept standard
setup. Accelerate with Up and use two short left corrections on England.
At each results table press Right and Enter to open the standings.
Enter advances to the next preview. Egypt preselected the car used in
England. Move Left once to the second car. California retained it.
Move Left once again to the first car. Finland preselected that car.
Keep the first car on Finland and the standard setup throughout.

Label the three rival teams A, B and C in their finishing order on
England. Compare the car colours in each result with the team emblems
in the standings. Times below are minutes, seconds and hundredths.

| Circuit | Player time | Rivals at finish, fastest first | Standings in displayed order | Rounds remaining |
|---|---|---|---|---|
| England | 2:20.31 | A 1:33.25, B 1:36.69, C 1:37.29 | A 10, B 6, C 3, player 0 | 3 |
| Egypt | 3:58.64 | C 1:50.72, B 1:54.28, A 2:00.52 | A 13, C 13, B 12, player 0 | 2 |
| California | 3:00.33 | A 2:11.04, C 2:11.41, B 2:11.52 | A 23, C 19, B 15, player 0 | 1 |
| Finland | 3:09.52 | B 2:03.59, C 2:13.21, A 2:15.59 | A 26, C 25, B 25, player 0 | Final |

Each finish awarded 10/6/3/0 in race order. After Egypt, A and C
occupied separate first and second rows. After Finland, C and B
occupied separate second and third rows. Both pairs kept their order
from the previous standings. In each case the lower-ranked rival won
the latest race and had the shorter sum of displayed times (C 3:28.01
against A 3:33.77, then B 7:46.08 against C 7:52.63).

Both pairs also had identical counts by finishing place. After Egypt,
A and C each had a win and a third. At the end, C and B each had a
win, two seconds and a third. In both ties the higher row belonged to
the earlier winner. Taken alone, these two completed-race ties cannot
distinguish a comparison of wins or placings followed by another rule
from preservation of the prior order. The [withdrawal example](#a-tie-after-withdrawals-and-a-relaunch)
rules out always keeping that order. Neither tie involved the player.

On Egypt a wrong-direction warning appeared after wall contact.
It was visible at 2:50.85 and absent by 2:57.52. The race continued
and the finish received a time. These samples do not establish the
trigger, duration, recovery mechanism or any penalty.

After four fourth-place finishes, Enter from the final standings led
to the failure message. Advance to the cards, move Right once and
press Enter. The second card remained locked and selected. Left and
Enter reopened the first introduction, then Enter returned to England.
Completing the schedule with zero points did not unlock the next tier.

### Steering and direction warning

On another fresh profile, after leaving the stationary single race,
set one lap and novice single-race rivals. Enter the first league with
the initial team, first car, automatic transmission and standard setup.
Use fixed 50,000 cycles. Hold Up, steer toward the road and use brief
Down presses with Up released when off course. In this drive on England
the position reached third in the opening seconds, then dropped to
fourth after contact with the verge.

The wrong-direction warning appeared above the road, below the position
strip. In a sequence of native pictures it was visible at race clock
readings around 1:17, 1:19, 1:21 and 1:25 and absent in intervening
samples around 1:18, 1:20 and 1:22. The clocks continued advancing.
The direction changed during the sequence, so these samples establish
repeated visibility only. They do not measure a fixed flashing period.
After a final stretch using Up alone, the last sample showed fourth
at 4:36.77 on the first lap. This drive ended before the finish.

### Confirming a league exit

On a new default profile, enter the first league and retire on England.
The report showed **10/6/3/0**, one round completed and three remaining.
Enter advanced to Egypt. Esc, Left and Enter confirmed leaving. The trophy
cards returned with the second league locked. Accepting the first card
again showed the introduction and England. Retiring there again produced
the same first-round totals and counts. This check covers re-entry in
the same session after a withdrawal.

### Live camera references

On two separate profiles use the initial team, single race, England,
the first car, automatic transmission and the default three laps.
Leave the car stationary through the countdown. These checks used
fixed 50,000 cycles, native 640 × 480 pictures and zero-based pixel
coordinates from the top left. They give a framing reference.
No distance in metres was measured.

| Key | View on the first profile |
|---|---|
| F1 | Clear forward view with a separate lower-right gauge. |
| F2 | Dashboard with integrated instruments in place of that gauge. |
| F3 | Bonnet in the foreground with the separate gauge restored. |
| F4 | The whole car from behind, with the separate gauge. |

Press F4 again, then F5 through F8 individually. All six pictures
starting from the first F4 kept the same chase framing. For a repeatable
check, take the bounds of red paint inside x 190–456, y 251–466. Count
pixels with red above 55 on an eight-bit scale and greater than 1.8 times
each other channel. The bounds were x 228–407 and y 267–417 inclusive
in all six samples. F1 restored the clear view. On the other profile
F4 after the start gave the same bounds, then F1 restored the clear view.

On a third profile advance to Egypt in the first league. Use the same
team and car, automatic transmission and standard setup. This run used
maximum cycles. The grid was in daylight on a light sandy surface.
F4 gave the same bounds in two samples with the car stationary. The
rear window looked pale blue here and grey in England. These checks do
not cover moving chase distance or a water crossing.

On the first profile, leave via the last pause action and return to
the single-race cards. Down and Up left England selected. Right
twice moved through Egypt to California. A further Right left California
selected. These steps showed no night selector.

### League playback and return

Finish one lap on England with the initial team, first car and standard
setup. Open playback from the results table. The first shot showed the
countdown from trackside. A footer identified the driver and camera.
F1, F2, F3 and F4 showed the same four kinds of view as in the live test.
F4 again and then F5 through F8 left the chase view visible. F1 restored
the clear view. Right, Left, Up, Down, Space and Tab in succession
left that view and the same driver visible. The replay clock advanced
between samples. This does not exclude other effects of those keys.

Leave playback running through the finish. The race table returned on
its own, with the same four times and points and playback selected.
Enter started again at the trackside countdown. Press F4 and Esc.
The table returned over the chase image. Right and Enter advanced to
the standings with one round counted. This check covers the first
league round only and makes no measurement of playback speed.

### Single-race finish and replay

1. On a fresh profile set the lap count to one. Return to the machine,
   keep the first circuit (England), first car and automatic transmission.
   Hold Up to accelerate. The reference run completed a lap without steering
   corrections, with repeated wall contact. The last sampled racing HUD
   before the line showed fourth place.
2. The finish showed a five-place records overlay on an exterior view.
   The player's time occupied the first row and the other rows were empty.
   The record rank therefore differed from the position in the race. Three
   actions along the bottom offered playback, another race and leaving.
3. Enter on the first action replayed the grid countdown from trackside.
   F1 showed an unobstructed forward view, F2 included the dashboard and
   F3 looked over the nose. Esc returned to the table over the current replay
   view. Enter again restarted playback at the grid. F4 showed a chase view
   from behind the car. These observations apply to playback.
4. Esc restored the table again. Right twice, then Enter returned to the
   animated interstitial. Esc returned to the room.
5. In that same session open records in settings. The initial total-time
   table showed three laps, five empty rows and dimmed playback. Down
   selected the second row. Enter on the time field switched to lap times
   and exposed the completed lap on the first row. Up selected it. Playback
   stayed dimmed and Enter on that action left the table in place.
6. With the first row selected, return to total times. Right twice from the
   time field selected the lap count. Enter advanced it through five, ten
   and one. At one the recorded time appeared and playback became available.
   Right twice and Enter loaded the race and replayed the grid countdown.
   Esc returned to the same one-lap records page with the time field active.

### Single-race repeat

On another fresh profile use the same car and one-lap circuit with novice
rivals. Wait at the grid until the clock passes 16 seconds and then hold
Up. The resulting time of 2 minutes 41.14 seconds occupied the first row.
Press Right once and Enter on the middle action. The same circuit restarted
at the countdown with both clocks at zero. Both best fields showed the
earlier finish time. Hold Up immediately for the repeat.

The faster result of 2 minutes 23.81 seconds took the top row. The
previous 2 minutes 41.14 seconds remained in second with the same initials
and car. This shows insertion of a second result in a partially filled
table. It does not settle equal times or eviction from a full table.

Open the one-lap records for that circuit. Both total and lap tables kept
both entries in that order. On totals, Down selected the second row.
Enter on playback showed the delayed start. Esc restored the table with
the first row selected. Playing that row showed the quicker departure.
The lap table had playback dimmed.

### What survived a relaunch

1. Close the emulator after the replay check above. Start `STARTH.EXE`
   on a separate copy of that drive. Accept the first team and initials.
   In settings the race length was still one. Open records. The one-lap
   total was already selected with the same first-place time and playback
   available.
2. Move Right twice to the length filter and press Enter three times to
   reach ten. The table emptied and playback dimmed. Esc to settings
   showed a race length of one. Reopening records restored the ten-lap
   filter. Change it back to one, then Right twice and Enter. Playback
   returned to the grid countdown. Esc twice returned to settings.
3. From the first settings row press Down twice and Enter twice to set
   five laps. Down twice and Enter enabled multiplayer rivals. Down once
   and Enter disabled the timed ghost. Esc twice returned to the team
   chooser. Edit all three initials as above and confirm. From the room
   use Esc twice to exit to DOS.
4. Close the emulator and launch again from a copy of that drive. The
   first team showed the edited initials. All three settings changes
   survived. Records still opened on the one-lap filter with the same
   result under the earlier initials. This separates the race length,
   the last records filter and the name on an existing result.

## Coverage limits

The distinction below applies to the English DOS screens reached in
these runs. The [scope decision](S2_SCOPE.md) identifies the edition.

| Screen or path | Observed limit | Evidence |
|---|---|---|
| League pause | Restart absent from the three actions | [Mode comparison](#races-and-returns) |
| Timed finish | Playback absent from the two actions | [Both finish choices](#timed-laps-and-records) |
| Timed records | Playback present but disabled on the observed totals and laps | [Records checks](#timed-laps-and-records) |
| Single-race records | Playback available for a saved total, disabled on the lap table | [Single-race repeat](#single-race-repeat) |
| Second league | Card present, locked after failure even when reselected at startup | [Two relaunches](#a-tie-after-withdrawals-and-a-relaunch) |
| Local multiplayer | Reached the two team selectors and backed out. No linked session attempted | [Room navigation](#navigation) |

## What still needs observation

Every observed first season ended with the player in fourth place.
The [league rules task](https://github.com/danmigdev/the-screamer-experience/issues/365)
in 3.04 owns the winning run, the screens after qualification and the
exact boundary tests. Add those observations here when the player
qualifies. The following questions remain open.

| Unverified question | Repeat procedure | Milestone and owner |
|---|---|---|
| Launcher coverage and other editions | Repeat the five room destinations, a finish and a relaunch on the three other launchers. Start a separate table for each newly approved installation or language. | 3.02 #351, 3.04 #361, 3.10 #399 |
| Intro edges and other idle screens | Record uninterrupted startup to the first interactive frame. Compare with the return from initials and idle on a different room destination. | 3.04 #361 |
| Unlocked teams and course choices | Repeat the pickers after progression and compare the visible lineup and day/night choices. | 3.03 #360, 3.04 #362, 3.07 #379 |
| Device and setup effects | Repeat with a second input device. Vary one panel per run and compare the same slot on another car and team, after a race and after relaunch. Check the effect of detail and damage separately. | 3.04 #363, 3.05 #370 and #372, 3.06 #378 |
| Other finishes, timeout and penalties | Compare a podium finish with the observed single-race result. Test time limits where supported, HUD warnings and resets separately. | 3.04 #364 and #367, 3.05 #372 |
| Moving cameras, night and water | Compare the chase view at matched speeds, check a night start and observe a verified water crossing when those routes are available. | 3.06 #375–#377 |
| Promotion and later screens | Finish ahead of rivals. Capture the final report, every subsequent prompt and the next card. Follow newly opened tiers to completion. Record the return to registration and repeat after a normal exit. | 3.04 #365 |
| Qualification, ties and team bonuses | Compare adjacent final ranks and ties involving the player. Vary previous order and number of wins separately. Check rewards on the same team, another team and a clean profile. | 3.04 #365, 3.07 #379 |
| Retry, skip and resume | Leave before and after a scored round. Compare cancellation, confirmation, relaunch and any offered retry or skip. Record changes in points, costs and the next preview. | 3.02 #351, 3.04 #365 |
| Timed records and ghosts | Compare a ghost's full lap with the recorded drive. Check equal and invalid laps, a faster replacement, a full table and any new challenge revealed by progression. | 3.04 #366 |
| Replay controls and limits | Compare a full playback with the original race clock and camera changes. Check early exit, long recordings and unavailable playback. Use invented recordings for public tests of invalid input. | 3.04 #368 |
| Multiplayer beyond team selection | Confirm both choices with independent controls and check the return path. Record network and serial screens separately only in an authorized isolated environment. | 3.08 #389, #391 and #392 |
| Sound and disc behaviour | Repeat the same transitions with a private listening setup and owned media. Compare cue onsets and volume persistence separately from visual timing. No audio claim is made here. | 3.09 #394–#398 |
