# Unlock screens and persistence for #31 and #32

## Goal

Measure the effects of the original menu shortcuts on the track row,
driver selection and difficulty choices. Check the first appearance,
location, timing and persistence of any notification. Separate a
shortcut result from any award reached by championship play.

## Method

Follow [the observation guide](../MEASURING_THE_ORIGINAL.md).
Use fresh, private DOSBox profiles and a separate writable copy for
each trial. Select shortcut entries by ordinal from the user's
archive at observation time. Keep all letters private and out of
scripts, captures and logs. Inspect only visible output, sound and
timing. Retain profiles opaquely for separate restart tests. Do not
inspect the contents of saves.

## Checks

Compare ordinary selection and unlocked rows in both directions.
Match names and announcements against the user's text keys. Measure
visible intervals and use repeated trials for timing. Change options,
revisit the same screen and relaunch with the same progress. Check
where the additional car appears and whether it can be selected.
Record unresolved questions separately.

## Capture setup

The private trials below used the supplied high-resolution edition
under DOSBox 0.74-3, maximum cycles and no skipped frames. A trial
identifier denotes the corresponding `test` folder. Each new trial
began with an empty progress directory and no choices. A relaunch
reused only its own scratch drive after an ordinary exit on the main
page. Only identified menu entries from the user's copy were sent,
with native recording disabled during input except for direct
selection-page tests where letters never appear on screen.

Shortcut ordinals count from one. Text keys count from zero following
`FrontEndPack::TextLines`, which removes asterisk comments. Screen
coordinates use the 640 by 400 picture. Remove each repeated sixth
row in a 640 by 480 native PNG before comparing palette indices with
the glyphs and sprites from the same copy.

## Track row

On the main page activate row 2, then use ordinary play, accept the
name and move right. In A, B and C the names match the six forward
entries in order. Right at the end stays on the sixth. In D, row 7
on its own gave **twelve consecutive choices**. From the first entry
each Right moved forward one position, including from the sixth to
the first reverse layout. Right at the twelfth stayed there. Left
moved back to the eleventh. Each settled name matched the corresponding
`TRACKDAT.TXT` name in face 2 of `MENUH.FNT`, ramp 2, at y 324.
The first entry had only the right arrow. The sixth and seventh had
both and the last had only the left. The two idle arrows match
`MENUH.SPR` members 0 and 1 at (17, 201) and (477, 201) within the
picture. The reverse row uses the same controls.

### Notice and timing

The announcement matches all nontransparent shades of **MENU 53**
in `MENUH.FNT` face 1, ramp 2, at (177, 64) beneath the title.
The full line is centred. Its cadence continues while stationary,
sliding, moving back to earlier tracks and pressing against a limit.
It is already visible during the first fade-in while the original
first course is selected. There is no need to reach a new course.

The first native AVI of each trial recorded the change from the name
ring into the track row. At 70.007141 Hz, compare the nontransparent
letter pixels to their palette colours. The following measurements
use the first and last fully bright onsets in each AVI. All video
packet timestamps were contiguous. Each complete bright or dark
interval lasted 22 or 23 frames.

| Trial | First onset | Last onset | Cycles | Mean frames per cycle | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 74 | 1374 | 29 | 44.828 | 0.64033 |
| B | 72 | 1147 | 24 | 44.792 | 0.63982 |
| C | 71 | 1146 | 24 | 44.792 | 0.63982 |
| D | 80 | 1827 | 39 | 44.795 | 0.63986 |

For A through C the median period was 0.63982 s, range 0.63982 to
0.64033 s. The independent reverse-row trial D agrees. Use 0.32 s
lit and 0.32 s dark. In A the fully lit intervals include 74–96 and
119–140. The earlier, dimmed line can be seen during frames 35–51.

### Returning to the track row

In A, move from the sixth back to the fourth choice. Esc to the name
ring then Enter opened the fourth choice without the announcement.
After backing out and exiting normally, a new process opened the same
fourth choice and reached the sixth. The second and third native AVIs
of A have no bright match in 393 and 391 frames. In D the eleventh
choice similarly remained active after returning from name entry.

In E, use row 2 on a fresh profile and exit **before opening the
track row**. After restart the first track row displayed the notice.
The bright intervals in its first AVI include frames 93–114 and
137–159. Enter car selection and press Esc to return to the first
track. The second AVI shows no notice over 324 frames. Back out to
the main page, enter row 2 again and open track selection. The third
AVI has no bright match in 321 frames.

In I, start without shortcuts and move to the third course. A further
Right had no effect and the right arrow was absent. Supply row 2
while still on track selection. The right arrow appeared beside the
third choice, and Right then reached the fourth. The notice appeared
during that same visit. Its first partial interval at full brightness
lasted only three frames (75–77), followed by the usual cadence at
100–122 and 145–167. Esc to the name ring and Enter reopened the
fourth choice with no notice in 375 frames.

M first used row 2 on main, then left the track row and re-entered.
Repeating row 2 on the track row itself gave a confirmation sound but
no notice in 268 frames. After another visit, row 7 gave the same
sound and a new notice (bright intervals 93–114 and 138–159 in M's
second AVI). Subtracting the aligned CD audio and comparing the
first 200 ms of `MENU9.RAW` gave normalized correlations above 0.99
in I and both M captures. This distinguishes an accepted repeat
from a missed shortcut.

Model a pending notification that survives an exit before the track
page opens. On that opening, consume it and keep the blink active
only for that visit. Leaving for either the name ring or the car row
ends it. An increase while the page is already open takes effect
immediately. A repeat at the same availability does not renew it.

P tested reducing the available set while a reverse layout was
selected. Activate row 7 and move to the eighth course. Return
through name entry to clear the first notice. Activate row 2 on
the track row. The original still showed the eighth entry and both
arrows. Right did nothing. Left moved to the seventh, retained on
the next visit. The AVI has a confirmation cue at frame 73.8 and
one movement cue at 386.6, with no announcement over 495 frames.
This tests the visible row only. Launching the retained entry after
the reduction was not checked.

## Car selection

Trial G activated row 1 on a fresh profile, chose ordinary play and
accepted the first course. The sequence of names and transmission
labels after each Right matched the twelve ordinary entries followed
by **one additional automatic**. The additional name matches
`CARDAT.TXT` 72, at x 271 and y 66. The same name occurs at 78.
The transmission label matches MENU 37 at x 137 and y 290.
Both use `MENUH.FNT` face 0, ramp 2. At this last choice only the
left arrow is visible. Another Right stays on it. Left goes back
to the twelfth choice with the manual transmission label (MENU 38).
Right returns to the additional automatic. Captures r11–r13, back
and return verify these steps.

Enter launched the first race. After Esc out of the race, return to
the main page and exit normally. In a separate process, select the
same course. The additional automatic was still the selected choice.
Left and Right repeated the same two choices. This demonstrates both
availability and retention of the selected car.

Trial L entered the ordinary car row on a fresh profile. Right at
choice twelve kept the selection there with no right arrow. Activate
row 1 on this screen. The right arrow appeared beside the same choice
and Right then selected the extra automatic. Esc to tracks and Enter
returned to the extra car. Conversely, row 6 by itself in N retained
the ordinary twelve choices even when pressing Right at the end.
In O and Q the row 1 shortcut also gave the thirteenth automatic
in a fresh championship and in the first special mode respectively.
Both rows stopped there when pressing Right again.

## Difficulty

The second option is rendered by the menu letter scene. Compare
its selected row at picture y 146–183 after the letters settle.
Group adjacent bright strokes, compare the gaps with the candidate
MENU keys, and compare the individual glyph masks with the fresh
default and its ordinary rotation. MENU 11 has eleven contiguous
letter cells. MENU 12 has an intervening space. This distinguishes
the bonus label from the neighbouring key.

| Trial | Procedure | Observed MENU keys |
| --- | --- | --- |
| H | Fresh Options, then three Enter presses | 9, 10, 8, 9 |
| F | Activate row 6 on main, open Options, then six Enter presses | 11, 8, 9, 10, 8, 9, 10 |
| F, second process | Restart after the last choice in F, then five Enter presses | 10, 8, 9, 10, 8, 9 |
| J, second process | Activate row 6, exit from main before opening Options, restart, then four Enter presses | 11, 8, 9, 10, 8 |

These observations support a persisted **current difficulty** for
the shortcut. Enter advances from the extra setting to the lowest
ordinary one. The bonus does not reappear in the ordinary cycle.
The trials cannot establish the rotation after a championship award.

H also activated row 6 on the selected difficulty after the ordinary
rotation. The pixels of the selected line stayed unchanged until
Enter advanced directly to MENU 8. Subsequent choices were 9, 10, 8
and 9. In K, activate row 6 while the default is selected. The
displayed text still matched 9 after moving Up and Down. Esc out of
Options and Enter back into it reopened on the same line showing 11.
Thus the changed setting can take effect before the label refreshes.

## Evidence and limits

The seventeen trials A through Q used 22 isolated launches. All
reported an isolated desktop, successful process and desktop cleanup
and unchanged source hashes. Three short private excerpts retain
the native ZMBV and PCM streams from A (announcement), D (the change
from forward to reverse) and I (the live unlock). All three decoded
without errors. In D the sixth name is visible on frames 821–928,
the seventh on 929–1034 and the eighth on 1035–1142.

These are shortcut observations. None establishes a new championship
award, an unobserved difficulty in another league or the precise
models of obscured opponents. No original files, captures or letters
are included.
