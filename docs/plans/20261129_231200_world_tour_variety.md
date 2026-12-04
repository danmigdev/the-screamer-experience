# World Tour length and road variety

Keep the existing US sprint available. Its 16 saved AI runs covered the route in
3:58–4:41, with a median of 4:26. Prototype the US Tour at 46 minutes of driving
over six stages, inside a playtest range of 40–55 minutes. Time in menus and
at checkpoints sits outside the driving target. Offer a stage checkpoint so a
player can resume the tour across sessions.

## US Coast to Coast Tour

These are fictional roads suggested by regional geography. The distances are
starting points for authored layouts and need timing with the player physics.

| Stage | Target | First layout and driving rhythm |
| --- | ---: | --- |
| Pacific port and foothills | 7 min / 13 km | Long dockside straight into offset right-angle streets, a blind hill crest, then broad hillside sweepers. Asphalt with a short brick warehouse approach. |
| Sierra crossing | 8 min / 15 km | Stepped climbing hairpins, a high pass with changing camber, then a descending sequence of linked reversals. A ridge alternative takes wider curves on gravel. |
| Basin and mesas | 8 min / 19 km | Alternating fast basin bends and a narrow canyon with short-radius corners. Use dry asphalt through the basin and dusty hardpack below the cliffs. |
| Plains and rivers | 8 min / 22 km | Faster high-crown road with long curves over rolling ground, a stepped river descent and a tight bridge approach. Give the alternate bank a separate levee alignment. |
| Great Lakes to the Appalachians | 8 min / 17 km | Lakeshore curves into short, irregular forest bends. Merge damp tarmac and coarse gravel at a disused rail crossing. |
| Atlantic harbor | 7 min / 14 km | Rock cuts and descending bends open into a causeway, switchback ramps and a fast port finish. Banks, sightlines and corner order differ from the Pacific opening. |

The first playable pilot should be the Sierra crossing. Block out the asphalt
and gravel variants as independent centerlines with different grade and curve
profiles. Test their merge points and driving times before building scenery.
Then pair it with the Plains and Rivers stage to catch a route that feels like
the same road at two speeds.

The standalone Sierra and Plains stages now have distinct point-to-point roads.
Sierra climbs through tight grade reversals to a high pass, descends in linked
sweepers and ends in a tighter foothill canyon. Plains uses long high-crown
bends, a low river crossing and a rolling ridge on the approach to the finish.
The lengths below are from the drivable line, including its short runout.

| Original stage | Road | Relief | Leading AI finish |
| --- | ---: | ---: | ---: |
| Sierra Crossing | 26.07 km | 832 m | 7:31.47 |
| Plains and Rivers | 28.56 km | 83 m | 7:58.25 |

## Shorter national tours

Use four stages for roughly 20–30 minutes. Reserve the six-stage budget for
the largest crossings. Each stage has a driving feature of its own.

| Tour | Target | Four-stage layout |
| --- | ---: | --- |
| Italy | 24 min | Coastal tunnel bends, an uphill hill-town circuit of narrow paved streets, rolling vineyard switchbacks, then an alpine ascent with a short gravel fork. |
| India | 26 min | Western coastal causeways, open dry plateau sweepers, staggered ramp turns on a terraced climb, then narrow foothill reversals. |
| Japan | 23 min | Harbor ramps, wet foothill curves, a steep pass with decreasing-radius bends, then a volcanic plateau with long crests and sightlines. |

## Audit the road, then play it

Run `python -I tools/route_variety.py --min-pieces 32` to see large overlaps
between the five existing route layouts. With the chain lengths for wrapped
sections, pass repeated `--chain-length LIBRARY=PIECES` options. Use
`--fail-on same-run` to gate reuse between legs a driver can encounter on one
run, or `--fail-on any` to include alternate branches and other tours. Exit 2
in a gated audit means wrapped sections still lack chain lengths.

With `MAP1=119`, `MAP3=188`, `MAP4=193` and `MAP5=405`, the audit at 32 pieces
finds 17 alternative-branch matches and 78 cross-route matches. Prairie Highway and Lone Star
Plains share 77 positions. Canyon Country, Hoggar Spires and Altiplano each
share 109 positions with the other two. The audit found no overlap of 32 or more on a single run. These counts refer to
positions in a source chain, regardless of reversal. They do not measure
distance or compare separately authored shapes.

Plan new stages around distinctive combinations of corner order, elevation,
road width, braking rhythm and surface. Use the interval audit to find
repeated source geometry and compare the centerlines, grade profiles and
surface transitions of neighboring stages and branch alternatives. Drive each
prototype in chase and cockpit views and record stage time, repeated-stretch
feedback and the moments drivers remember before fitting its stage timer.

## Playable road pilots

`tools/content/tour_pilots.py` writes two original, standalone track packs.
Sierra Crossing has a 9.2 m road, a string of turning reversals and 111 m of
elevation change. Plains and Rivers uses a 14 m crowned road, a wider rhythm
of linked bends and bridges on two river crossings. Both use the short
return loop required by the current track-pack format. Their open Tour
extensions will need the streamed World course format.

Build the local packs with the usual NumPy and Pillow environment. Use an
existing CC0 Roadster pack, or generate one with `tools/content/make_samples.py`
and the pack builder.

```powershell
python -I tools/content/tour_pilots.py work/tour_pilots
python -I tools/content/pack_build.py --all work/tour_pilots
TheScreamerExperience.exe --track-pack work/tour_pilots/build/tracks/cc0_sierra_crossing.scpk --car-pack PATH_TO_CC0_ROADSTER.scpk --player
TheScreamerExperience.exe --track-pack work/tour_pilots/build/tracks/cc0_plains_river.scpk --car-pack PATH_TO_CC0_ROADSTER.scpk --player
```

## Point-to-point Tour stages

`tools/content/open_tour.py` uses NumPy, Pillow and SciPy to export authored
roads to the existing World course format. The exporter builds the sample
CC0 Roadster and embeds it in the stages. Each course carries an open racing
line for each of the ten starting positions, an original sky, a clock and
a finish plane. These stages run directly through `--course` and need no
classic-game files.

```powershell
python -I tools/content/open_tour.py work/open_tour
TheScreamerExperience.exe --course work/open_tour/sierra_crossing/course.txt
TheScreamerExperience.exe --course work/open_tour/plains_river/course.txt
```

The two exported courses are independent. Linking them in a longer Tour
still needs connecting stages or checkpoint transitions and a resume flow.

## Progress

- Audited all five existing layouts without loading game assets.
- Verified wrapped and reversed intervals, fork reachability and gate exit
  statuses with tiny synthetic manifests.
- Built both original track packs, checked their scenery clearance and grid on
  the CPU, and validated each with a full headless race. Sierra Crossing ran
  its 1.99 km first lap in 53.90 s. Plains and Rivers ran its 4.56 km first
  lap in 79.80 s. Both checks had zero wall impacts.
- Exported both stages as native open courses. The CPU finish tests completed
  with all ten cars finishing and zero wall impacts. Checked the first-part
  grid spacing, the terrain clearance and the finish-plane placement.
