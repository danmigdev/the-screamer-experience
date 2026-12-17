# Championship screens and audio for #136

## Goal

Document the picture screens and transitions needed for #30. This
supplements the [championship observations](20261217_131601_championship_observations.md).
The main plan covers competition rules and progress.

## Measurement design

Use the supplied copy and native DOSBox high resolution captures from
the first race, a successful finish, a restored session and a loss.
Check screen differences against picture and font members from the
same copy. Identify text by file and index. Read visible coordinates
from the 640 by 480 output, with the origin at the upper left.
Identify sound starts by correlation against the captured mix and
inspect continuity between screens. Use AVI frames for durations.
Keep screenshots, recordings, local analysis and all content private.

## Checks

Compare multiple independent trials for timing. Test navigation on
private disposable profiles, copying prior progress opaquely for
resume. Record evidence by capture identifier, controls, limits of
the observations and any unreached screens.

## Picture identification and coordinates

The high resolution PNGs repeat each fifth row once. Dropping every
sixth row restores **640 by 400**, the coordinate system below. Compare
palette indices at matching positions with the PCX members in
`GFX/GRAF.DAT`. All differences on the picture screens lie inside the
glyph bounds or the standings rectangle. The matching background is
the **league picture** for both the welcome and standings. The first
league matches `CHAMP0H.PCX` and the two indistinguishable pictures
listed under second league controls. The prompt before race two uses
`CHAMP5H.PCX`. The loss uses `CHAMP4H.PCX`.

All text keys below index the result of `FrontEndPack::TextLines`
from zero. That method removes lines beginning with an asterisk and
keeps blank and separator lines. Font face indices also start at zero.
Matching the nonzero shades
of each glyph from `MENUH.FNT` and the picture's palette gave the
following top left origins. The ramp is 2 throughout this table.

| Screen | PNG evidence | Text key | Face | x | y |
| --- | --- | --- | ---: | ---: | ---: |
| Welcome | scoreA 2 | CHAMP 20 | 3 | 159 | 64 |
| Welcome | scoreA 2 | CHAMP 21 | 3 | 123 | 124 |
| Standings title | scoreA 2102 | CHAMP 12 | 2 | 133 | 4 |
| Before race two | scoreA 2105 | CHAMP 47 | 3 | 145 | 64 |
| Before race two | scoreA 2105 | CHAMP 48 | 3 | 107 | 124 |
| Loss | timeoutno 13 | CHAMP 58 | 2 | 227 | 64 |
| Loss | timeoutno 13 | CHAMP 59 | 2 | 161 | 102 |
| Loss | timeoutno 13 | CHAMP 60 | 2 | 177 | 140 |
| Blinking prompt | careerC 2, scoreA 2102 and 2106, timeoutno 13 | MENU 56 | 0 | 131 | 380 |

The listed keys reproduce every foreground shade. Repeated strings
have identical glyphs, so captures alone cannot distinguish the two
first-league name keys, 12 and 21, or the repeated greeting. Use
the corresponding key group for each screen. Read the actual strings
at run time. With W equal to the sum of the glyph advances including
the final spacing, `321 - 2 * floor((W + 2) / 4)` fits all the centred
origins above. This is equivalent to `S1CentredX(W - 1) + 1`.

### Standings

Compare scoreA 2102, scoreB 13, timeoutno 11 and careerC 1470.
The darkened rectangle covers x 32 through 607 and y 72 through 343
inclusive. Regressing the mean RGB of the darkened picture against
the source on the same captured palette gave a slope of 0.542 and
correlation 0.995 outside the lettering. The two existing overlay
passes for records approximate this attenuation.

Use face 0 and ramp 15 throughout the table and below it except for
the blinking prompt. Positions below are the glyph origins before
transparent margins.

| Field | Key or format | x | y |
| --- | --- | ---: | ---: |
| Race heading | CHAMP 2 | 57 | 96 |
| Place heading | CHAMP 0 | 177 | 96 |
| Time heading | CHAMP 4 | 341 | 96 |
| Score heading | CHAMP 6 | 493 | 96 |
| Race number | One-based ordinal between hyphens | 77 | 124 |
| Place | Integer or a dash | 177 | 124 |
| Time | Two digits each for minutes, seconds and hundredths, separated by dots | 281 | 124 |
| Score | Integer or a dash | 533 | 124 |
| Total | CHAMP 10 followed by colon and two digits | 315 | 300 |
| Target | CHAMP 8 followed by colon and the target | 239 | 348 |

The six row origins advance by 28 pixels. Use normal glyph advances
for the race number, headings and target. Place, time and score use
20 pixel cells going right from the listed x. Centre the glyph advance
inside each cell. A vacant time replaces the six digits with dashes
and retains both dots. Timeout shows a zero time. The total's colon
begins at x 504, then its two digits use the same cell rule from x 514.
The target's colon begins at x 359. These positions distinguish the
two-digit place and a zero total from the shorter successful result.

Reconstructing the text masks with these rules gave **zero differing
glyph pixels** across scoreA 2102, scoreB 13, scoreParentA 2021,
timeoutno 11, careerC 1470, scoreD 2549 and scoreE 1895–1897.
This includes two occupied rows and a two-digit total. Before race
three, scoreE 1898 and 1899 match the same CHAMP5H background, keys
47 and 48 and positions as before race two. Car selection at 1900
leads to the third course's loading picture at 1901.

## Controls and saved state

Each screen remained visible until input in the observed intervals.
The tests below used separate private launches, with an opaque copy
of scoreA progress where needed. Check the indicated PNGs before and
after each press. Neither the save format nor any save values were
inspected.

On a fresh run, P8 starts on its first line. In screens136o, Down
selected the second line. Enter opened the name ring. Esc returned to
that same second line, Esc again returned to the main page and Enter
reopened P8 on its second line. Up moved to the first line. PNGs 1–8
show this sequence. The accompanying AVI matches member 47 on both
returns and reopening, 48 on both line changes and 50 on either
departure to the name ring. All seven matches after subtracting the
aligned CD signal have normalized correlation above 0.98.

| Screen | Enter | Esc | Other checks and evidence |
| --- | --- | --- | --- |
| First welcome | Car row | Main page | Left and Space had no effect in screens136k 3–6. |
| Restored standings | Next race picture | Stays on standings | Left and Space also stayed in place in screens136i 13–16. A separate 340 ms Esc hold had the same result in screens136m 13–14. |
| Next race picture | Car row | Main page | Left and Space had no effect in screens136j 14–17. |
| Car row | Load the scheduled course | Previous picture | screens136n 3–5 returned to the welcome. screens136m 15–17 returned to the next race picture. |
| Standings after timeout | Loss picture | Stays on standings | screens136o 14–16 held Esc for 300 ms, then used Enter. |
| Loss picture | Main page | Stays on loss picture | Left and Space also stayed in place in screens136l 9–13. |

On each observed return to the main page the bright lettering is
on the second line, matching timeoutno 14. The initial main page in
first 0 highlights the first line.

The standings in scoreA 2102, scoreB 13 and afterD 4 have identical
palette indices throughout the first 456 captured rows, above the
blinking prompt. This confirms restoration of the successful result
even after the failed second attempt. The first welcome in scoreA 2
matches savedEscape 13 and savedTimeout 13 over the same region.
All fifteen additional sessions, screens136a through screens136o,
reported an isolated desktop, successful process and desktop cleanup,
and unchanged source hashes.

## Timing from independent AVI trials

The private runs `screens136a` through `screens136h` used DOSBox
0.74-3, fixed 110000 cycles, no skipped frames, and native AVI with
embedded stereo PCM. Runs a through c resumed independent opaque copies
of scoreA. Runs d through h used fresh profiles. The following tables
use zero-based frame numbers at 70.007141 Hz. The suffix after the
letter identifies the AVI within that run. Compare frames within one
recording, never elapsed host seconds between key presses.

A transition to another picture drops the old picture to black in one
frame. The black intervals below include both endpoints. To locate full
brightness, sample the mean RGB of a fixed grid in the central area,
outside the blinking prompt. Identify the first frame of the stable
plateau that persists to the next key. The start of a fade is the first
frame after the black interval.

| Clip | Black after name | Fully lit | Black after standings | Fully lit | Black before car |
| --- | --- | ---: | --- | ---: | --- |
| a0 | 569–589 | 622 | 792–815 | 846 | 1015–1033 |
| b0 | 499–519 | 552 | 723–747 | 777 | 942–960 |
| c0 | 570–590 | 623 | 793–816 | 847 | 1019–1037 |
| d0 | 426–446 | 477 | — | — | 652–669 |
| e0 | 365–385 | 416 | — | — | 534–551 |
| f0 | 340–360 | 391 | — | — | 516–534 |

After name entry both paths have 21 black frames (0.300 s). The
standings take another 33 frames to reach full brightness and the
welcome takes 31, counting the fully lit frame. The next-race picture
follows 24 to 25 black frames with 30 to 31 frames of fade-in. Before
car selection the black interval is 18 to 19 frames.

| Clip | Retry fade starts | Black before standings | Fully lit | Black before loss | Fully lit | Black before main |
| --- | ---: | --- | ---: | --- | ---: | --- |
| d1 | 846 | 880–935 | 968 | 1069–1089 | 1120 | 1304–1305 |
| g0 | 715 | 749–804 | 837 | 1009–1030 | 1060 | 1317–1318 |
| h0 | 714 | 748–803 | 836 | 1007–1027 | 1058 | 1312–1313 |

Declining the retry after a timeout gives 34 frames of fade-out then
56 black frames. The score appears over 33 frames. The loss follows
21 to 22 black frames and fades in over 30 to 31 frames. Returning to
the main page leaves two black frames. These are visible timings on
the measured machine, including any loading.

Count bright pixels in the prompt rectangle at the foot of the screen.
In d0 that line is lit on frames 482–531 and 572–621. In a0 it is lit
on 682–731, 771–791 before the cut and 861–910 after it. In g0 it is
lit on 877–926 and on 1057–1106 and 1146–1195. The cycle persists
across the change of picture. Model approximately 50 frames on and
40 off. Do not start a new blink on entry.

## Audio

Compare the left minus right signal in the embedded 44.1 kHz PCM
with the supplied CD audio. Locate matching offsets by normalized
cross-correlation, then subtract aligned stereo samples and compare
the residual to the user's `SOUND.DAT` members resampled from
11025 Hz. The following member numbers are zero-based.

* Runs a0, b0 and c0 keep the same menu song uninterrupted through
  the name, restored standings, next race picture and car display.
  The first and last one-second windows each match with correlation
  above 0.999 and no sample drift. Opening the career page matches
  member 47, movement matches 48 and leaving the page matches 50
  (all above 0.98 after subtraction). The last starts at audio
  equivalents of frames 344.15, 304.95 and 344.98 respectively.
  No further cue accompanies the picture changes.
* In d0 and f0 the menu song continues from the welcome into car
  selection, stopping at loading. In d0 the last audible frame is
  895.5 and loading first appears on 896. The first circuit's music
  then starts on transition to the grid. Trial e0 had a discontinuity
  in the CD match and was excluded from the continuity check.
* In d1, g0 and h0 the race song continues through the retry question.
  The menu song restarts before the standings and continues through
  the loss picture and main page. The first and last one-second
  windows from the returning standings each match above 0.999 without
  drift. The only menu cue detected after the standings appear is
  member 47 on return to the main page, at the equivalents of frames
  1305.07, 1318.22 and 1315.08 respectively (correlation 0.998).
  There is no separate sound on acceptance of the standings.

## Finish overlay

The private PNGs scoreParentA 1856, 1909 and 1970 all match the
first-place extra line at **y 124**. This corrects the former estimate
of 120. It uses GAME 11 at x 233 with `GAMEH.FNT` face 0, ramp 2.
The next line uses GAME 1 and 0, separated by a space, beginning at
x 147 and 260 respectively at y 180. The second course's winning
finish in scoreE 1824 has the same extra line. The same font and
ramp match GAME 2 and 0 on scoreParentB 1952, GAME 3 and 0 on
scoreA 1936 and GAME 10 and 0 on careerC 1390. None includes the
extra line. In each case the total time
appears at y 240 with colon separators. The corresponding standings
use dots instead. The course time and place overlay lead to standings
without another key. In scoreA, the first available standings PNG
is 2086, before the next Enter following PNG 2104.

### A first-place finish on video

The separate fresh session scoreScreens136A drove from the visible
speed and radar using ordinary controls. Matching the lap indicator
against earlier PNGs triggered capture only during the last lap.
The native AVI has 2,032 consecutive presentation timestamps at
70.007141 Hz. The process exited, the private desktop closed and
the original hashes were unchanged. This is one successful timed
finish. The PNG evidence above independently verifies the text.

| First event or interval | AVI frames |
| --- | ---: |
| Both result lines first visible | 754 |
| Last change of the underlying race picture | 1100 |
| Identical copies of that frame | 1101–1122 |
| Fade to black | 1123–1156 |
| Black | 1157–1212 |
| Standings first visible | 1213 |
| Standings at full brightness | 1245 |
| Cut to black after Enter | 1791–1814 |
| Next race picture first visible | 1815 |
| Next race picture at full brightness | 1845 |

The result appeared 369 frames (5.271 s) before the fade and 459
frames (6.556 s) before the standings. Direct comparisons of decoded
RGB frames confirmed the hold. There was no intervening retry prompt.
The score text in PNG 1778 also matches the rules above without a
single glyph difference.

Member 70 of `SOUND.DAT` starts near frame 758.2 (normalized
correlation 0.926 over the onset window and 0.860 over the whole
sample). This confirms one occurrence without establishing a general
rule for choosing commentaries. The menu song restarts at the audio
equivalent of frame 1190.1. From the first standings frame through
the next race picture the maximum absolute difference from aligned
CD audio was one signed PCM unit per channel.

## Opening championship difficulty

Compare the first checkpoint-clock refill at the start line in
ordinary play and in the championship. Use a fresh profile, the
first circuit, third car entry and an uninterrupted accelerator
from before green. Match the options row against the calibrated
letter masks in the [unlock observations](20261217_143715_unlock_screen_observations.md).
Identify the refill from the connected bright digits, then verify
each displayed digit by matching every nontransparent shade of
`GAMEH.FNT` face 6 in ramp 2 at y 32. The numbers below are visible
clock readings from those captures. Neither the game's timing tables
nor its saved values were inspected.

| Private trial | Mode and selected option | PNGs | Displayed seconds |
| --- | --- | --- | --- |
| ordinaryA1 | Ordinary, MENU 8 | 57, 58 | 9 → 51 |
| ordinaryB1 | Ordinary, MENU 9 | 54, 55 | 9 → 41 |
| ordinaryC1 | Ordinary, MENU 10 | 54, 55 | 9 → 36 |
| ordinaryE1 | Ordinary, MENU 11 via row 6 | 53, 54 | 9 → 36 |
| ordinaryX1 | New championship with MENU 10 selected | 56, 57 | 9 → 51 |
| scoreParentA | First league, fresh | 128, 144 | 9 → 51 |
| scoreParentB | First league, fresh | 128, 144 | 9 → 51 |
| scoreScreens136A | First league, fresh | 112, 128 | 10 → 51 |
| scoreA | First league, fresh | 128, 144 | 9 → 50 |
| careerC | First league, first car entry | 78, 79 | 9 → 51 |

The four fresh championship runs with the matching car have a median
first observed refill of 51 seconds, range 50 to 51. The retained
screenshots in these runs are spaced sixteen snapshots apart. The
exact change is between them. The adjacent captures in careerC
confirm 9 to 51. Among the ordinary choices tested, only MENU 8
(difficulty A) reproduces the first league's refill. The two highest
settings are indistinguishable by this particular clock check.
As a control, ordinaryX1 changed the Options difficulty to MENU 10
before starting a new championship. PNG 1 verifies that selected
line, PNG 4 the opening league picture and PNG 5 the third car
entry. The adjacent clock captures still match A. This rules out
simply inheriting the selected ordinary difficulty for the opening
race clock. All five additional runs had isolated desktops, clean
process and desktop exits and unchanged source hashes.
This comparison does not measure opponent speed or later leagues.

## Early elimination test

The [principal observations](20261217_131601_championship_observations.md)
confirm that a score of zero can end a league while its target is
still reachable. The separate question is whether a podium finish
can also end it once the target becomes unreachable.

Resume an opaque private copy of scoreA. Seek additional third places
using accelerator, braking and steering decisions from visible speed,
position and radar. Use the extra car available through menu row 1
on the disposable copy. Compare the total, remaining races, maximum
score and picture after acknowledging the table. Preserve a new
session only by copying its progress opaquely into the next test.
Do not treat a lost non-podium result as evidence of a separate
arithmetic rule.

The private trial scoreCondition2A restored the single five-point
result (PNG 13), selected the additional automatic on course two and
finished fifth at 175.59 s. The second row showed zero points. The
standings in PNG 2405 show a total of five. Enter led to the loss
picture in 2407. Even four perfect results would yield only 41, but
the fifth place also independently disqualifies the player. This
trial alone cannot distinguish the two explanations.

An independent retry from the same five-point profile,
scoreCondition2B, finished second at 172.40 s. PNG 2681 shows
seven points on the second row, total twelve. PNG 2682 shows the
next course picture after Enter. Both course-two trials passed
isolation, exit and source identity checks.

Ending the emulated session at that next-course picture did **not**
retain the new second row on the next launch. In the follow-up
scoreCondition3A, PNG 4 still showed only the opening five-point
row. PNG 8 shows the second course loading again. Contrast this with
scoreA, which had already started loading the next course before
the session ended. This establishes that acknowledging standings
alone is insufficient in the observed path. It does not identify
the exact write event.

The repeated second race in scoreCondition3A ended fourth at
175.69 s with zero points, total five (2358), then the loss picture
(2360). This also leaves both explanations possible. The three
second-course attempts took about six minutes each and yielded only
one podium. A further control therefore starts directly from the
successful second race in scoreE to test the later courses.

The independent control scoreCondition3B restored fourteen points
(PNG 4), then loaded course three (8). It finished first at
183.69 s. The score was nine, total 23 (2378), followed by the
next course picture, car selection and fourth loading picture
(2380, 2382, 2383). The last two sessions both exited cleanly on
private desktops and retained the source hashes.

The first league trials alone did not resolve early elimination
after a scoring finish.
On the latest path even two more third places would leave 33 points
before the last race. One win could still reach 42. The fourth and
fifth places observed on course two each scored zero, so neither
establishes an independent check of the maximum possible score.
These observations support elimination on zero points and do not
establish an additional scoring rule.

## Second league controls

The private scoreM trial completed the opening league with fifty
points. PNG 3180 shows CHAMP 32, 33 and 34 at y 64, 102 and 140
in face 2, ramp 2. PNG 3185 shows the following welcome matching
CHAMP 23 and 24 at y 64 and 124 in face 3, ramp 2. Both pictures
carry the MENU 56 prompt at y 380. The supplied CHAMP0H, CHAMP1H
and CHAMP2H have identical index images and RGB pixels. All three
match the welcome equally well. A screenshot cannot identify a
unique member among them. PNG 3188 shows car selection and PNG 3192
the first loading picture.

Resume an isolated copy of that trial. Compare the first refill
against the ordinary controls above, then seek low scoring podiums
to test elimination while a race remains. Use only visible markers,
input events and the original's own progress changes. Stop after
four trials even if the arithmetic check remains unresolved.

On the first restart, scoreConditionL2A PNGs 4 and 5 reproduce
scoreM 3180 and 3185 exactly above the blinking prompt. The extra
automatic reached the start line with eleven seconds showing (68).
The following four PNGs display 42 and PNG 73 shows 41. Exact matches
against the clock glyphs confirm the readings. The displayed change
of 31 seconds agrees with the ordinary B change of 32 to within one
countdown tick. The different crossing time and car prevent an exact
pairwise comparison. The other controls differ by at least five
seconds. This observation concerns the clock only.

The same trial finished third in 103.56 seconds. PNG 1424 shows
the second league's title matching CHAMP 14 at (111, 4), face 2,
ramp 2. Only the first row is occupied, with five points, a total
of five and a target of 46. The target starts at (239, 348) as in
the opening league. The next picture matches CHAMP5H and the same
CHAMP 47 and 48 as before (1427), then car selection (1429) and the
second course loading screen (1430). The private desktop and source
checks passed.

On the next restart scoreConditionL2B restored that five-point row
(13), then the next race prompt (14), car selection (15) and loading
for race two (17). Another third place at 165.65 seconds gave a
second five-point row and a total of ten against 46 (2142). Enter
advanced to the next race picture (2145), car row (2147) and loading
for race three (2148). Both desktop and source checks passed. Four
wins would add 36 points, reaching 46 exactly. A second or third
place in any remaining race would therefore put 46 out of reach.

The third attempt, scoreConditionL2C, restored the ten points (4)
and loaded course three (8). Its clock reached zero on lap two
(1752). The retry prompt (1906) matches GAME 19, 20 and 21 at
(153, 104), (275, 184) and (287, 244) respectively in face 3 with
ramps 2, 2 and 14. Enter returned to the grid (1907 and 1908).
This attempt passed the isolation and source checks but supplied
no scoring result.

The fourth and final attempt, scoreConditionL2D, resumed a separate
copy of the same ten-point profile. PNG 4 from each of L2C and L2D
matches L2B 2142 pixel for pixel above the prompt. After a faster
start, the clock dropped from one (740) to zero (750) on lap one.
The same retry prompt appeared (849) and Enter returned to the grid
(850 and 851). The session exited cleanly and the source checks
passed. This ended the first four attempts.

These trials confirm advancement when a perfect remaining record
would **exactly** reach the target. Neither timeout supplied a
scoring finish with the target out of reach. A follow-up below
tests that case directly.

## Second league follow-up

The independent scoreP trial completed course three in this league.
For up to four additional trials use its radar steering and normal
pace on that circuit, starting from the saved ten-point standings.
If it yields a win, seek a second or third place on course four.
Check the score, remaining races, target and screen after Enter.
Continue to keep the prior progress and all captures private.

The first follow-up, scoreConditionL2E, restored the ten points
(PNG 4) and loaded course three (7). It finished first at 150.35
seconds. PNG 1577 shows five, five and nine points, total 19 and
target 46. The three remaining races can still reach exactly 46
with wins. Enter advanced through the next race prompt (1579),
car row (1581) and fourth loading picture (1582). The isolation,
exit and source checks passed.

The second follow-up, scoreConditionL2F, restored those 19 points
(PNG 4) and loaded the fourth course (7). Fourth place at 166.46
seconds gave zero points (2331). Enter showed CHAMP4H with the
same keys 58 through 60 and positions as the earlier loss (2333).
The zero on this row still leaves two possible explanations for
the loss. Desktop, exit and source checks passed.

**A scoring finish can end the league early.** The third follow-up,
scoreConditionL2G, started from exactly the same private progress
as L2F. PNG 5 matches L2E 1577 at every palette index. Course four
loaded at PNG 8. This time the result was third at 163.53 seconds.
PNGs 2239 and 2246 show all four rows with no zero scores. The
places are third, third, first and third, worth 5 + 5 + 9 + 5 = 24
against 46. Two remaining wins can reach only 42. Enter led directly
to the loss picture. PNGs 2247 and 2248 match L2F 2333 and 2334 at
every palette index. The same CHAMP 58 through 60 appeared. The
desktop, process and original source checks passed.

The observed rule is to show the standings first. A zero score
ends the league independently, as in the early first league losses.
For a scoring result, compare the total plus nine times the number
of remaining races with the target. Equality advanced twice, with
ten points after two races and nineteen after three. Falling short
ended the run after race four despite the podium. This is a
behavioural description inferred from the screens. No executable
or save contents were examined.

## Private evidence

Short, locally retained AVI excerpts preserve the original ZMBV and
PCM streams. The welcome excerpt starts in d0 at keyframe 300, the
resume excerpt in a0 at 300, the loss excerpt in d1 at 600 and the
finish excerpt in scoreScreens136A at 600. All four decoded without
errors. No captures or user content are included in the repository.
