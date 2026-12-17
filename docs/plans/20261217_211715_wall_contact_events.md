# Wall contact events for classic races (#181)

## Report and scope

The driver reports very few visible sparks when striking a barrier.
The earlier [boundary survey](20261217_202347_grass_boundaries.md)
located reproducible left and right wall hits, including low barriers
and corrections from the driving area. Check which of these contacts
reach the visual effects system and where the events are placed.

## Plan

Follow the classic fixed-step wall and object contacts through the
race and scene to the effect event queue. Compare short scrapes,
hard impacts and slow touches on recorded inputs in private CPU
probes. Keep car-to-car response, damage, input and driving intact.
Where effects miss a real contact, isolate the visual event from the
gameplay contact. Verify that the effect ends after separation.

Use invented geometry for any regression tests. Compare the recorded
positions and the counts and locations of generated events. Keep all
traces, captures and generated content private. The source of a
visual issue alone cannot establish the original game's behaviour.

## Measured route

The classic player resolves wall contacts inside its 50 Hz steps.
The later scene solver treats it as an obstacle, corrects the
position and skips creating environment events for it. The scene
queue therefore stayed empty in all ten solo reproductions even
on the frames of a direct hit, a continuing scrape or a lamp strike.
The effect system registered zero wall sparks in all ten.

Keep the first actual face of the accepted sweep. Ignore subsequent
clearance probes. For a course line alone, project the crossing
corner onto the selected line and place it at an estimated bumper
height of 0.4 m above the local road plane. This height is a visual
choice for a two-dimensional boundary. Record the incoming normal
speed, sliding speed and change in normal velocity from the model.
The scene's existing 2 m/s impact threshold distinguishes a new
impact from a scrape. Supply a scrape only while the car is touching
and moving along the wall at least 2 m/s before the push. In the slow
test the car was moving at 1.33 m/s but the response changed normal
speed by 8.55 m/s. Measuring only the displaced tyres produced two
stray sparks.

The classic player also knocks over street lamps before the scene
contact pass. Supply one impact when a standing lamp tips. Loose
course objects have no reliable metal identification. Cones, signs,
gates, rough ground, water and positional corrections during tumbling
produce no new event. Preserve the existing scene events and append
these contacts only for the current frame's visual effects. Damage,
race statistics and the replay's 44-byte contact records retain the
original scene queue.

## Reproducible CPU checks

Run a dry solo classic race from the first slot with the first car,
difficulty B, a three-second countdown and one lap. Simulate at 60 Hz
and hold full throttle from the countdown without braking. Apply the
indicated signed steering input between the two times in seconds
relative to green. Use zero steering elsewhere. Negative is left.
Each pair in the results counts spawned impact sparks and scrape
sparks. Dry High gave identical counts in chase and cockpit. Dry Low
used chase. Wet Low used cockpit with the effect wetness set to one
while replaying the same driving inputs.

| Circuit and event | Steer | Start to end | Contact time | Speed in m/s | Dry High | Dry Low | Wet Low |
| --- | ---: | --- | --- | ---: | --- | --- | --- |
| 1 left touch | −1.0 | 0.0333 to 0.3933 | 0.367 | 1.33 | 0 + 0 | 0 + 0 | 0 + 0 |
| 3 left hit | −1.0 | 4.4333 to 5.2333 | 5.100 | 26.25 | 140 + 0 | 56 + 0 | 56 + 0 |
| 3 right scrape | 0.2 | 0.4333 to 2.8333 | 3.400 to 3.517 | 16.39 | 0 + 34 | 0 + 13 | 0 + 13 |
| 2 right impact and scrape | 0.4 | 4.6333 to 7.0333 | 6.450 to 6.683 | 31.12 | 140 + 86 | 56 + 34 | 11 + 6 |
| 3 right impact and scrape | 0.7 | 5.3333 to 7.7333 | 6.850 to 6.967 | 32.65 | 140 + 39 | 56 + 15 | 11 + 3 |
| 3 street lamp | 1.0 | 5.8333 to 6.1832 | 8.950 | 41.6 | 140 + 0 | 56 + 0 | 11 + 0 |

The earlier circuit 3 locations stayed dry under cover. At exposed
sites wetness reduced the counts. The right scrape produced seven
scrape events. The lamp produced exactly one event. None of the
31 checks emitted a new wall event or wall sparks after separation.
The additional cases included another scrape, a repeated touch,
two lamps around a wall hit and the forward circuit 3 boundary case
from #183. All 6,670 paired rows across the ten baseline chase
traces matched after excluding wall time. All 18,751 driving rows
including the quality and camera variations matched after also
excluding camera columns.

Private evidence is under `work/before` and `work/verify`. The
probe uses the engine race, scene and CPU particle simulation.
Spawn counts do not measure screen visibility. Camera clipping,
short GPU recordings and a comparison with the original require
separate evidence. The synthetic classic checks cover the position,
normal and incoming speeds for drawn walls on both sides and the
fallback for a course line without a drawn face.
