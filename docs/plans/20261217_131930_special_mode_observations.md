# Special mode observations for #135

## Goal

Collect player-visible evidence for #29 on the two remaining P7 lines. Check
the selection screens, the starting grid and clock, bonuses, contacts,
results, retry choices and any visible persistence. Keep implementation
and release work outside this observation pass.

## Method and comparisons

Follow [the measuring guide](../MEASURING_THE_ORIGINAL.md) with the supplied
copy, high-resolution launch, classic DOSBox 0.74-3, maximum cycles, zero
frameskip and private scratch copies without the settings file or prior
replays. Use the built-in PNG and AVI captures and the mixer. Keep the
captures private. Refer to text by file and index. No inspection of program
state or code.

* From a fresh session compare the highlighted line before entry, after
  backing out and after returning from each result.
* Use the default driving view. Compare the last countdown frame with the
  first frame of movement, then read the last HUD time before and first
  after each line, checkpoint, new impact or passage. Check the same
  observations on two selectable tracks and two difficulty levels.
* Compare elapsed and remaining time to separate clock awards from ticking.
  Pair audible events in the same recording and check the actual capture
  time base. Time each result from its first visible frame to the first
  retry frame. Repeat timed comparisons three times if reachable.
* Compare visible records and resume choices before and after the modes.
  Keep unresolved cases explicit. Previous inventory descriptions are
  hypotheses until checked against the captures.

## Evidence

The private runs use fresh isolated desktops, the same private disc image,
the default first car and transmission, the default rear chase view, and
the default options unless stated. No unlock was used. Native PNGs and
ZMBV AVIs are 640 × 480. The initial AVI streams report 70.007141 Hz.
Frame numbers start at zero, with pixel coordinates from the top left.
Capture names below are local references only.

### Navigation

* From the opening movie, confirm and then move down twice on the main
  page and confirm. The first highlighted P7 item is `MENU.TXT` 29.
  One or two downward moves select 30 and 31 respectively. Both lead
  directly to the name ring, track and car screens. Neither asks for a
  run type. See `cone1` and `sla1`, PNGs 0 through 4.
* Backing out of the name ring returns to the selected P7 line. A second
  back action selects the parent on the main page. Reopening retains
  the last P7 line. See `nav2`, PNGs 5–9 for G5 and 10–13 for G4.
* On both first-track starts, the HUD shows one lap, position one and
  no prior lap time. No other racing car is visible. The stationary
  clock shows 15 seconds and the first green frame shows 14 seconds.
  The elapsed clocks stay at zero until crossing the start line.

### Grid position

The special modes have the same starting view as a solo G3 run on
track 1. Compare `nav1` PNG 5, `sla1` PNG 5 and `lap_s1aim` PNG 719.
The static road crop x 160–469, y 260–298 matches at all 12,090 pixels.
At both y 401 and 408 the white map edges are at x 79 and 92. In
`grid_delay` PNG 3 the normal HUD shows position ten, and both rows
have edges at x 74 and 87. The back row is common to the starting
views. The selected side differs. This supports grid slot nine in both
special modes by comparison with the
[prior solo G3 observation](20261204_083627_s1_front_inc7a_time_attack.md).
The one-car position counter alone cannot give a grid slot.

### Contacts on the first track

In `cone1`, holding the accelerator straight ahead, two knockdowns
are followed by increases from 11 to 12 seconds at frame 1040
and to 13 seconds at 1047. Both displaced props are airborne at
1049. In `sla1`, the same path hits a gate post under the bridge and
another beyond it. Both fly clear of the car. There is no upward jump
in the clock across either contact (frames 751–939).

### First line

Hold the accelerator before green. Do not steer. Select track 2 by
moving right once on the track screen. For the second difficulty, open
the options, move down once and confirm once. The PNGs numbered 1 and 2
in the runs ending in `p` show the change. Read the centre clock on
the frames immediately before and at the first increase. The last column
identifies the frame of the following decrement.

| Private AVI 0 | Mode | Track | Difficulty | Before and after in seconds | First change frame | First decrement frame |
|---|---|---|---|---|---|---|
| cone1 | G4 | 1 | Default | 9 to 16 | 651 | 716 |
| sla1 | G5 | 1 | Default | 9 to 16 | 526 | 596 |
| cone2 | G4 | 2 | Default | 9 to 16 | 563 | 632 |
| sla2 | G5 | 2 | Default | 9 to 16 | 567 | 638 |
| cone1p | G4 | 1 | Next harder | 9 to 11 | 570 | 630 |
| sla1p | G5 | 1 | Next harder | 9 to 11 | 568 | 634 |
| cone2p | G4 | 2 | Next harder | 9 to 11 | 542 | 612 |
| sla2p | G5 | 2 | Next harder | 9 to 11 | 545 | 616 |

These are displayed readings, one pass for each combination. Both
tracks give the same readings for both modes. The harder selection
reduces the observed refill by 5 seconds. This comparison alone cannot
identify the source of the award or how much time carries over. The
two tracks might have equal awards at each setting. A displayed
increase cannot be used directly as the configured award.

An additional test delays acceleration until the clock reads 9 at the
grid. Both first-track runs cross with 4 displayed. G4 shows 15 from
frame 410 of `grid_delay` AVI 0 and 14 from 469. G5 shows 15 from
frame 412 of AVI 1 and 14 from 468. Delaying by about five seconds
reduces the observed refill reading by one second, consistent with the
one-fifth carry in R7. This does not distinguish an exact fraction
from a nearby value.

### Standing still through expiry

On the first track at the default difficulty leave the car stationary,
confirm the first answer twice and choose the other after the third
timeout. Read the first frame with the clock at zero, the first with
`GAME.TXT` 22, then the first with 19. The last two events define the
duration. I identified each line by its stationary ink pixels across
different backgrounds. In the native image 22 occupies x 184–456,
y 216–273, and 19 occupies x 154–484, y 124–182, inclusive. No other
result line, record prompt or replay intervened.

| Private run | AVI | Zero | Result | Retry | Elapsed frames | Seconds |
|---|---|---|---|---|---|---|
| idle_c1 | 0 | 354 | 423 | 774 | 351 | 5.014 |
| idle_c1 | 1 | 464 | 534 | 886 | 352 | 5.028 |
| idle_c1 | 2 | 464 | 534 | 906 | 372 | 5.314 |
| idle_s1 | 0 | 369 | 439 | 790 | 351 | 5.014 |
| idle_s1 | 1 | 460 | 531 | 882 | 351 | 5.014 |
| idle_s1 | 2 | 463 | 533 | 885 | 352 | 5.028 |

G4 median 5.028 s, range 5.014–5.314 s. G5 median 5.014 s,
range 5.014–5.028 s. All six AVI streams have consecutive presentation
timestamps. The final trials included a confirm press during the result
which did not skip it. The longer G4 interval has no established cause.
Zero on the display precedes the result by 69–71 frames in this test.

Both modes offer `GAME.TXT` 20 first. Confirm returns straight to a fresh
countdown in the same event, alone, with the clocks cleared. Moving down
and confirming 21 returns to the main page on the P7 parent. Opening P7
again highlights the mode just played. See PNGs 6–13 of either idle run.

The mixer recordings contain a repeated cue over the music near expiry.
For example a 300 ms window beginning at 7.60 s in `idle_c1` WAV 1
has a normalized correlation of 0.82 with WAV 2, and 0.87 and 0.81
with `idle_s1` WAVs 0 and 1. This was measured on the mono average
of each 44,100 Hz stereo capture. Other trials scored below 0.24 for
that window. The music alone correlates strongly later, so this is
insufficient to identify every voice variant. The WAV and AVI hotkeys
start different clocks.

### Driven comparisons

For these additional runs only, use fixed 110000 cycles and disable
the music before starting the race. Keep speech enabled. Use ordinary
accelerator and steering inputs guided by the visible minimap in the
native PNG captures. Repeated screenshots can slow play in real time.
All readings use the HUD or AVI frames, never the input script clock.
Record the first track's tables before and after the event. In
`lap_c1` the starting difficulty is unchanged. In `lap_s1easy`
and `lap_c1easy` move the difficulty forward twice from its default
to the easier selection. The first crossings there show 9 to 21
seconds (AVI frames 822 and 818 respectively).

On timeout, declining retry leaves both visible tables unchanged.
In `lap_c1`, PNGs 3 and 393 match byte for byte. In `lap_s1easy`,
so do PNGs 4 and 552. These comparisons test the displayed tables
after a failed run, without inspecting any save files.

### Gate awards

In `lap_s1easy` I found five increases after the starting line. The first
two crossings take the car between upright posts. The third knocks a
post away just before the increase. Touching a post alone gave no
increase in `sla1`, yet knocking a post away also does not necessarily
prevent a crossing from scoring. The screen does not determine the
exact geometric boundary.

| AVI frames | Clock in seconds | Visible event |
|---|---|---|
| 1076–1077 | 18 to 20 | The first pair passes on either side under the bridge. |
| 1988–1989 | 7 to 9 | The pair passes on either side on the walled straight. |
| 2253–2254 | 5 to 7 | The right post is already in the air. |
| 2835–2836 | 0 to 1 | The clock had displayed zero since frame 2707. |
| 2970–2971 | 0 to 2 | The car passes between upright posts. |

These are displayed integers. The fourth reading shows that a moving car
can regain time even after zero has appeared for over a second. It does
not establish a separate one-second award. A further crossing while
braking to a halt does not visibly revive the car (PNGs 447–469).

The five events have a common sound. In the separate 44,100 Hz WAV,
average the stereo channels and search for the 250 ms portion beginning
at sample frame 681345. The other four matches, in order, begin at
sample frames 1255921, 1423505, 1789969 and 1873721 with normalized
correlations 0.870, 0.855, 0.775 and 0.815. These figures locate matching
portions of the sound. Its exact onset is uncertain. The corresponding
intervals measured solely in the WAV are 13.029, 3.800, 8.310 and
1.899 s. In the AVI the four intervals between the clock increases
are 13.027, 3.785, 8.313 and 1.928 s.

An independent sound check for #132 identified the cue using the
embedded AVI audio. In the zero-based sound archive order, member 82
matched the clean first gate and the third crossing with normalized
correlations of 0.941 and 0.943. The latter also had a member 30
contact match at 0.737. The G5 expiry at frame 3290 matched member
54 with correlation 0.984.

### G4 finish with cones left standing

On the easier setting in `lap_c1aim`, steer into the cone line on the
right. The clock increases repeatedly while knocking down a cluster
in the first bend (PNGs 130–150). It also increases for cones at the
tunnel entrance (183–184) and exit (233–237). Pass the later cones
along the left side without knocking them over (373–382). The clock
shows 4 seconds before crossing the line and 20 at the finish. After
one lap `GAME.TXT` 14 appears alone at the same pixels as in G5.
The total holds at 31.88 s and both lap clocks show zero. The first
result frame is 3054, the last is 3405 and the first retry frame is
3408. This single finish took 354 frames or 5.057 s from first
result to first retry prompt. No replay or record prompt intervened.

Declining retry retains the G4 selection (PNGs 505–506). The first
track's visible records match byte for byte before and after the lap
(4 and 510). Selecting the second G3 choice and the same track shows
the solo grid and a zero best lap (517).

### G5 finish after missed gates and contacts

The `lap_s1aim` run uses the same easier setting and music choice.
The first crossing changes the time from 9 to 21 seconds. The driver
passes some gates and misses others. After a single lap the clock
shows 2 seconds at AVI frame 3171. Frame 3172 displays 20 seconds
and only `GAME.TXT` 14 at x 139–501, y 216–273 inclusive. The total
holds at 33.62 s and the current and best lap displays read zero.
The camera follows the slowing car. The last result frame is 3523.
The prompt starts at 3526 with no replay, 354 frames or 5.057 s after
the first result. This is a single finish timing.

Declining retry returns to the parent with the G5 selection retained
(PNGs 707–708). The first track's tables before and after the lap
match byte for byte (4 and 712). Open the second choice of G3 for
that track. The grid shows no opponent and a zero best lap (719).
There is no sign of a G3 ghost from this G5 lap.

The #132 mixer comparison found strong matches to sound archive
members 72 and 70 in these G4 and G5 finishes respectively
(normalized correlations 0.984 and 0.955). A weaker match to 70
also occurred during G4, so the two matches do not establish that a
voice is unique to one mode. The same check confirms a G5 post
impact followed by a gate sound near the first gate, and seven
gate sounds over the successful lap.

### Second track and the intermediate checkpoint

Both second-track drives used the same easier setting and music choice
as the first-track finishes. Keep the same car and view. Read the
display immediately before and after the overhead checkpoint banner,
then at the first decrement. These are individual passages.

| Private AVI 0 | Start crossing | Intermediate crossing | Next decrease |
|---|---|---|---|
| lap_c2aim | 9 to 21 s at frame 869 | 2 to 20 s at 2531 | 19 s at 2565 |
| lap_s2aim | 10 to 21 s at frame 865 | 1 to 20 s at 2555 | 19 s at 2584 |

G4 knocks over cones on the approach. The display rises from 1 to 2,
3, 4 and 5 seconds at frames 2292, 2300, 2308 and 2315 respectively.
The later clock refill happens at the banner. G4 ultimately expires.

In G5 there is a larger observed gate award on leaving the tunnel.
The display decreases from 8 to 7 at frame 3700. A post is already
moving. The clock reads 10 from 3703 and 9 from 3772. The increase
is 3 displayed seconds. Do not restrict awards to the two values
previously suggested in the inventory.

G5 reaches the line while coasting with zero displayed (frames
4403–4491). The finish at frame 4492 still gives 20 seconds and
`GAME.TXT` 14. The total holds at 51.80 s. The line remains through
4844, followed by the prompt at
4847. The result to prompt interval is 355 frames or 5.071 s.
Across the three successful finishes the readings were 354, 354
and 355 frames, median 354 and range 354–355. This combines two
modes and two tracks, so it only describes the shared result flow.
After both second-track tests the next track selection retained the
prior track. An extra move selected a different track. The table and
ghost comparisons above therefore apply only to the first track.

### Evidence and open points for #29

Private excerpts retain the native video and audio streams. Their
names end in `first_hazards`, `cluster`, `clean_pass`, `contact_pass`,
`low_time`, `long_award`, `checkpoint`, `idle` or `finish`. The
frame numbers above always refer to the full original capture.
Both streams decoded for each of the 11 excerpts. The 20 sessions
all used verified private desktops, exited and closed the desktop,
and passed the original-file integrity check. Game files and captures stay
out of the worktree. No comparison build exists for these modes yet.

* The runs do not establish the effect of a second hit on the same
  cone, a second pass through the same gate, a reverse pass or the
  exact geometric test for crossing a gate.
* No clean sweep or alternative final message was observed. The
  conditions for the perfect and unsuccessful finish variants, and
  their voices, are open. A 4 s gate award was not confirmed.
* Only the easier setting reached the intermediate checkpoint.
  The observations support the existing R7 carry rule, but cannot
  establish the exact rounding or source of the award. The two
  tracks agree at the first line for all tested default and harder
  settings. No separate intermediate refill was seen on track 1.
* Visible tables and the solo G3 comparison do not establish every
  persistence rule. A prior populated history was not tested. No
  game state was inspected.
