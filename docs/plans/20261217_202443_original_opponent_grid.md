# Original opponent grid observations for #37

## Goal

Identify the ordinary cars and paints assigned to each starting
slot in a normal race and in the attract sequence. Check for any
appearance of the special car. Distinguish an assignment seen once
from one reproduced on independent launches.

## Method

Review private captures of the original grid and moving pack.
Use the car row as the visual reference for each model and paint.
Compare the two lanes and five rows while the grid is stationary.
Follow cars from the initial grid into clearer views of the pack.
Use stable silhouettes, window and lamp shapes, and paint patches.
Check for variation with restart, driver choice, circuit or league.
Record ambiguous identifications and any occlusion.

## Checks and boundaries

Follow the [measurement procedure](../MEASURING_THE_ORIGINAL.md).
New observations use only disposable private copies on a verified
isolated desktop and the original's own capture functions. Check
process exit, desktop closure and the source hashes for each run.
Use selection indices to describe observations. Keep the pictures,
analysis and all supplied data private. No engine changes in this step.

## What appeared in the normal race

The order refers to the original car selection row, counted from
one, including the manual entry for each body. A separate fresh
run (rowA, PNGs 001 through 012 and a continuous return through
the row) established a reference for all twelve ordinary choices.
The first entry of each pair displays the first paint. The next
entry shows the same body in its second paint. These observations
identify appearances. They do not measure how an opponent changes gear.

Start a normal race with the first choice. The player starts tenth,
on the right in the last row. From the driver's perspective the
odd positions are on the left. The following table compares all
nine opponents. Numbers in the evidence columns are zero-based
native video frame numbers, with the run identifiers below.

| Grid position | Row choice | Body ordinal | Paint ordinal | Normal pass | Attract evidence |
|---|---|---|---|---|---|
| 1 | 2 | 1 | 2 | 4536 | A 759, B 475 |
| 2 | 3 | 2 | 1 | 4591 | A 1480, B 1052 |
| 3 | 4 | 2 | 2 | 4666 | A 475, B 1764 |
| 4 | 5 | 3 | 1 | 4756 | A 2522, B 2840 |
| 5 | 6 | 3 | 2 | 4799 | A 162 and 2740, B 142 |
| 6 | 7 | 4 | 1 | 4859 | A 162 and 318, B 142 |
| 7 | 8 | 4 | 2 | 4923 | A 318 and 3670, B 4288 |
| 8 | 9 | 5 | 1 | 5036 | A 318, B 4981 |
| 9 | 10 | 5 | 2 | 5153 | B 5645 |

### Independent observations

On the first circuit compare the stationary near and far grids
in viewH and viewI with the departures in greenA and full01. The
nearest left rival starts outside most of the picture. It becomes
clear after departure. The two columns overlap farther ahead.
For a separate sighting of every car use the second circuit's
pass01 from [the object trials](20261217_133205_original_prop_observations.md).
That trial used the original timer shortcut and parked by the cone
row. The nine opponents passed the stationary player in the order
shown. At each listed frame a separate body and paint can be seen
at close range. The order of passing alone cannot prove grid order.
The two starting columns and the attract shots provide cross-checks.

Attract A and B were independent fresh launches with no menu input.
At 640 by 480 and about 70 Hz, A recorded 3827 frames and B recorded
7163, covering the whole first attract race. The opening camera
looks along the grid. In B 142, the nearest visible pair are
choices 6 and 7. As the next pair move into view they show choices
8 and 9 (B 295). The camera then cuts ahead of the leaders and
looks back (B 475), reversing left and right on screen. Compare the
subsequent close views with the car row. A and B show the same
paint pairs. The camera can skip a car sharing a camera post, so
the elapsed times of cuts alone do not identify positions.
No rival in either sequence showed the special car. The tenth
position in the attract sequence was never independently isolated.

For attract C use an opaque copy of the profile from driverA.
The demonstration starts on circuit two. The front group shows
choices 2, 3, 4 and 5 in order (C 528). The following group
includes choices 6, 7 and 8 (C 922 and 1015). Entering normal
selection afterwards still shows choice 12 (C PNG 007).
The observed demonstration keeps the same leader and opening
order across these two saved player preferences. A normal race
with choice 12 has choice 1 leading instead.

### Changing the player's car

The results fit taking the first nine choices in row order after
skipping just the player's exact choice. The other paint of that
body stays eligible. In particular there is no substitution of
the player's entire model, and the ninth opponent can still use
the other paint of the same model.

- Switch from choice 1 to 2 on the first circuit. Compare
  greenA and manualH at frame 470. The distant left leader
  changes from choice 2 to choice 1. The other clear left-column
  entries retain their paints. The same change was visible across
  the manual starts C through H.
- In driverA start with choice 6. Return to the main menu between
  normal races and select 8, 9, 10, 11 and 12 in turn. PNGs 002,
  005, 008, 011, 014 and 017 are the stationary grids, each preceded
  by its car screen. With choice 6, positions 1, 3 and 5 show
  choices 1, 3 and 5. Positions 7 and 8 still show 8 and 9.
  With choice 8, position 7 changes to 7 while 8 still shows 9.
  With choice 9, position 8 changes to 8. This pattern distinguishes
  skipping one choice from exchanging the player's paint with
  just one opponent.
- The last four driverA grids have identical RGB pixels in the
  four rectangles [106,186) by [259,291), [196,240) by [258,278),
  [246,284) by [255,274) and [311,350) by [264,290). These include
  the visible opponents in positions 7, 5, 3 and 8 respectively.
  They cover only those positions. The observations support the
  same ordering when the player's entry lies past the first nine.
- Start the normal mode on an opaque copy of the prior scoreM
  profile. That profile had the bonus entry available from earlier
  shortcut trials. The selected bonus player is visible in
  extraPlayerA 004 through 007. The visible rivals have ordinary
  bodies. The first three rectangles above match driverA 017
  exactly in extraPlayerA 005. The fourth also matches from column
  323 rightward, past the player's fin. The farther chase at 007
  shows choice 9 to the player's left.

### Special opponents

The bonus player choice and the extra difficulty have separate
effects. Compare aiP 007 and 008 with ai6 008 and 009 from the
[difficulty control](20261217_140724_race_picture_flips.md). With
the first player choice at the highest ordinary difficulty, the
near and far pictures still show mixed ordinary cars. On the extra
difficulty, each distinguishable rival shows the bonus body's fin
and single large central exhaust. Overlap prevents an independent
count of all nine bodies on that grid.

The final championship league is a duel. In scoreLast2, PNG 007
shows second place with one radar rival. PNGs 180, 216 and 252
show the bonus rival ahead, approaching and entering the tunnel.
These retained frames independently confirm the exception in the
[championship observations](20261217_131601_championship_observations.md).
The one-rival rule belongs to the duel. Selecting the bonus car
in a normal race leaves the player in tenth.

## Verification

The six new runs A through C for attract, rowA, driverA and
extraPlayerA each verified the isolated desktop, exited and
closed that desktop. All 53 source files retained their hashes
in each check. Only this observation record belongs in the
repository. The private images and recordings stay local.
