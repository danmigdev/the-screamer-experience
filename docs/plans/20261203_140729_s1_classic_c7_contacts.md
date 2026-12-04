# S1 classic model c7: drawn-body contacts, walls, tumble, kerbs (S1-008 defects D1-D4)

Created 2026-12-03 14:07:29. Fixes the four defects the S1-008 classic-default verification found (docs/S1_008_ACCEPTANCE.md, "Classic default verification (2026-12-03 14:00)"), then reruns its checks. Board card S1-008 (M1 "Shadow acceptance"). Work in the detached worktree wt/classic-c7 (uncommitted); evidence under sc/work/agent_s1_classic/20261203_c7/.

## Rules

- Owner decisions: walls act on the real outline of the HD car (the original wall response kept: speed x (1 - 0.9 s), knockback, yaw kick, steering blocked toward the hit side, slide cleared); geometry and contacts coherent (no visible interpenetration); left and right alike; the arcade model byte-for-byte unchanged (baseline trace).
- OpenScreamer may be read as a reference only; no original values in source or tests.
- CPU work BelowNormal, affinity 0xF0, `_CL_=/MP4`; one GPU job at a time through the s1_upscaler gate.

## Findings before the fix

- D4 is not a timing lag: the classic pose is applied (OnStep -> ApplyDriveState) before the AI substeps and UpdateSuspension in the same scene step, and nothing moves the car between UpdateSuspension and the drawn/traced frame. In all 11 spike frames of the follower run the tyre centre sits exactly at rest + kBump over the chassis plane: the c5 clamp of the classic car's wheel support to the chassis travel (ScreamerSuspension.cpp) holds the wheel below a remaster kerb that is more than 80 mm above the original road faces under the chassis.

## Design

- Drawn box: the classic car's footprint as drawn (ScreamerScene::CarBox of its slot, every frame) goes to the model (ClassicDrivingModel::SetDrawnBox): centre offset, half extents, roof.
- D2 walls: the corner probes against the original wall lines sit at the drawn box's corners (turned with the drawn body), and a wall hook (Race: CollisionWorld walls, the drawn box) pushes the core out of the remaster's drawn walls; the original response for the deepest new contact, push only for the rest. The engine's contact pass keeps a final positional push of the drawn box out of the walls (no impulse) as a safety net.
- D1 cars: the classic car is an obstacle body in the engine contact pass (other cars give way entirely, position only, no impulse; it yields only where the other car could not move). The classic tick's car contacts use the drawn footprints (the other car extrapolated to the time the tick is shown) instead of the circles: separation by the overlap, the original-style responses while the footprints touch.
- D3 tumble: the drawn body turns about its box centre; the drawn pose is lifted so the lowest corner of the turned box stays on or above the remaster's surface; the drawn angles ease to level before each touchdown; the walls act on the turned box's plan footprint. Core timing unchanged.
- D4 kerbs: the classic car's wheels rest on the remaster's surface up to a kerb height over the bump stop (the springs lift the body as for every other car); during a tumble the wheels stay at rest in their arches.

## Steps

- [x] 1. Source changes (ClassicDriving.*, Race.*, CarCollision.*, ScreamerCollision.cpp, ScreamerSuspension.cpp).
- [x] 2. Native unit tests (contact obstacle, drawn walls, tumble pose); build classic_c7; Python regression set; arcade trace.
- [x] 3. Rerun S1-008: clearance sweep and as-driven, tyre/road, classic contact scenarios, AI-path cases, follower alone (lap times).
- [x] 4. Guarded recordings (wall scrape, car contact, tumble, lamp post), frames inspected (see the log).
- [x] 5. candidate.patch, files.txt, report.
- [x] 6. Knock-over props (owner decision 2026-12-03): selection, mechanism, tests, S1-008 and lap reruns, knockover videos, patch.

## Knock-over props (owner decision 2026-12-03)

Request: the lamp posts and the sign board become knock-over props in classic races: hit by the classic car or an AI car, a prop tips over about its base away from the impact, falls under gravity and comes to rest (not through the road or a wall), no longer blocks, stays down until the race restarts; the car only loses a little speed (no stop, no knockback); data-driven selection (objects whose original counterpart is a sprite without collision, inside the original drivable area); every other wall as in D2; arcade unchanged; reusable by S1-070.

Findings (work/agent_s1_classic/20261203_c7/knock_select.py, knock_originals.py; behaviour only, nothing transcribed):

- The poles the test driver hits are not original objects: they are the remaster's 3D street lamps of the local generation (tools/street_lamps.py, placements in the content's MAP1_lamps.json). The original has nothing there, so its car drives through that spot. Of the 129 lamps, 19 stand on the original drivable area away from its wall lines (0.97-6.96 m from the nearest one): 17 "modern" and 2 "highway" lamps (lines 1124-1897 m).
- The sign board is the lower board of an original fence/billboard object (a2cca, alpha-tested parts) standing on an original wall line (0.00-0.22 m from it along its whole length): the original has its wall there, so it does not qualify and stays a D2 wall.
- No original object drawn as a sprite qualifies on MAP1: of the 91 alpha-tested placements with faces at car height on the drivable area, every one stands on a wall line (at most 0.22 m from it). The leaning strut at the start straight (line ~111 m) is part of an opaque tower (a1tow), not a sprite.
- The content carries no per-object identity for original objects; the lamps carry theirs in MAP1_lamps.json (base, triangle count; each lamp is one contiguous run of the track mesh).

Design:

- src/KnockProps.*: generic props from (base, triangle count) sources: the run of track triangles round each base found in the mesh, copied to the end of the static buffers as a draw of its own (world matrix: turned about the base), the originals made degenerate (not drawn, not ray traced). Reach test of a car footprint against the prop's foot at car height; tip-over about a horizontal axis (along the car's travel and away from it), a rod's fall under gravity (3 g / 2 h sin), contact with the drawn ground and walls (bisected), bounces at 25 % and rest; Reset. Reusable for S1-070 (any source list).
- Selection (src/ClassicDriving.*: ClassicKnockPropSpot): a base on the drivable area and more than 0.5 m from every wall line (an object on a wall line has the original's wall there). Race::SetUpKnockProps reads <track>_lamps.json beside the track file (classic races only; the arcade has no props).
- Scene (src/ScreamerKnockProps.cpp): the collision world is built again without the props (they are no walls any more, standing or fallen); the AI cars' footprints knock them over in the scene step, the classic car's drawn box in its contact pass; the car keeps 0.95 of its speed (a c7 design value, not an original one: the original loses nothing driving through), nothing else; the fixture lights on a fallen lamp go out; ScreamerScene::ResetSimulation and a new session stand them up again.

## Log

### 2026-12-03 (development)

- Arcade baseline: the agent_drift folder (baseline trace, test_d1.py) was removed by the owner's 2026-12-03 cleanup. The reference is the c6 run's arcade trace, which c6 found identical to the C5 baseline; the reconstructed baseline command (C5 content, autopilot, 1 lap, no opponents, 45 s) reproduces it exactly with the staged runtime (cc24d491...), so the comparison is like for like.
- Dev finding 1: Walls() passed only the wall-line push to HitWall/Crash, so drawn-wall hits had no push, knockback or yaw kick (the follower scraped a straight for 3 s). Fixed; unit test checks knockback and yaw on a drawn wall.
- Dev finding 2: the drawn walls include remaster objects inside the original road area that the original's fixed test-driver line brushes with the wider HD car: a leaning strut at the left edge of the start straight (line ~111 m), sign legs (0.5 m cylinders) at the pit side near the finish (line ~1695 m). A contact met across the path at the side of the box now deflects the car sideways past it (up to 0.5 m, as the original's wall lines push a probe across themselves); a leg met with the middle of the front stays a head-on wall hit. In the c6 runs the car's centre passed 1.1-2.4 m from that sign leg in every lap, so the drawn body (half width 1.47 m) went through it.
- Dev finding 3: steering right from 7 s crashes under the start straight's 3 m overhang (x 4..16, z 110..160): the tumble pose also stays under what is above the road (CollisionWorld::SurfaceAbove), the turn scaled down where it does not fit. The S1-008 tumble case keeps the verification's right_9.0 input, which tumbles in the open (9.90 s, z 196) once the HitWall fix is in.
- After the finish the AI cars pass the stopped classic car where the room allows; one that cannot (the gap to the wall too narrow) stops behind it without contact (classic_race dev run: car 6). A non-blocking (ghost) stopped car would be a visible interpenetration, so it stays solid.
- Dev finding 4: under a roof the scaled tumble turn scaled the raw angles (whole turns included); it now scales the angle as seen and fades to level near half a turn. The turn is fitted per step, so under a roof it can change by up to ~0.4 rad between frames (synthetic 3 m roof); in the open (scale 1) the drawn turn is unchanged.

- Dev finding 5: at 72 m/s the car moves 1.46 m a step and a 0.48 m bollard at the finish ended up inside the drawn box (follower alone, 132 mm into it). The drawn walls are now swept along the step's path in parts of at most 0.25 m (DrawnWallSweep); against a straight wall the result equals one push at the end.

- Dev finding 6: what looked like a bollard at the finish is the foot of a 9.4 m pole, with a sign board leaning over the road 2.59 m from it (the drawn box is 2.97 m wide): the test driver drove into the gap and stayed wedged (box 137 mm into the pole). A part of the sweep that the pushes cannot clear now stops the car at the last clear part, met head-on.

- Dev finding 7: wedged at that gap, a wall's yaw kick turned the car 0.1 rad in one step and the turned box reached into the pole (the sweep only moves the box). Where a step cannot be cleared and the last clear place is in a wall with the new heading, the heading keeps the last step's and the path is swept again (a car steering along a corridor just wider than the box goes on, its turn stopped).
- Process note: three earlier rerun shells started detached kept running after being stopped and wrote into the same folder; all were stopped and the final rerun was made once, from clean outputs, on the final build.

### 2026-12-03 final build classic_c7

- Runtime SHA256 0519bec54f0b4fb77e627b6e90a0a3590f8b59cb86337880f5a199005f60f552: native unit test 291/291 (25 new over the 266 of main: obstacle pass, drawn walls, knockback and yaw on a drawn wall, posts deflected / head-on / at 75 m/s, a gap narrower than the car, a corridor just wider than the car, tumble pose about the centre, level landings, roof); Python regression 297 tests (the 17 modules + test_s1_drive_data), 0 failures, 0 errors (work/agent_s1_classic/20261203_c7/final5/).

### 2026-12-03 S1-008 rerun on the final build (work/agent_s1_classic/20261203_c7/s1_008/)

Same content (the staged candidate-d1-20261203 content, read only; --driving-data passed explicitly), same scripts and limits (2 mm body and tyre, 1 mm initial tyre).

| Case | before (verification): car / box / wall / wallBox mm, tyre mm | c7 |
| --- | --- | --- |
| AI path (race, rear, wall, T-bone, side) | 0, tyre <= 0.030 | traces byte-identical to the verification's |
| classic_race | 1989 / 2101 / 209 / 459, 0.022 | 0 / 0 / 0 / 0, 0.021; 6 car contacts; laps 41.72 / 34.90 |
| classic_follower (9 AI) | 3482 / 3570 / 1522 / 1568, 18.2 | 0 / 0 / 0 / 16.7, 56.2 (one 22 cm step, wheel at the new cap) |
| classic_follower_alone (new case) | - | 0 / 0 / 0 / 12.9, 0.024 |
| classic_wall | 0 / 0 / 623 / 719 | 0 / 0 / 0 / 0 |
| classic_rear | 199 / 544 / 623 / 719, 0 contacts | 0 / 0 / 0 / 0, 2 contacts |
| classic_side_a / side_c | 562 / 724; 1218 / 1565 | 0 / 0 / 0 / 0 |
| classic_tumble | 0 / 0 / 1970 / 2199, tyre 1218 | 0 / 0 / 0 / 0, tyre 0.59; 9.90-11.55 s as before; body never below the road (tumble_ground: 0 frames over 2 mm) |
| classic_perm2 / perm5 / perm6_crash (Shadow AI) | 1323 / 1412; box 132; pass | 0 everywhere |

- The remaining box-only overlaps (12.9 / 16.7 mm, 4-6 frames; outline 0) are at the dead stop in front of the pole and sign-board gap at the finish. The 56 mm tyre: one 22 cm step at 75 m/s that needs more than the wheel's new climb cap (rest + 0.20 m).
- Clearance sweeps identical to the verification's (geometry only, the travel range unchanged); as driven, every corner >= 4.05 mm (tumble before -1.1 mm).
- Arcade baseline command: trace identical (2701 rows, 0.0 m).
- Same controller: c6 command (3 s countdown) follower alone before 41.53 / 36.73 / 34.59 s, after 47.43 / 39.31 / 48.18 s; S1-008 command (no countdown) follower 41.96 / 36.73 / 34.59 -> 48.56 / 43.16 (2 laps in 130 s), taps 38.17 / 35.99 -> 43.97 / 29.96. Up to the first lamp post (line 1690 m of lap 1): +0.66 s. The large changes come from head-on contacts with the remaster's 3D street lamp posts (0.5 m bases, 9.7 m tall) standing inside the original drivable area near the test driver's line (correction: not original sprites but street lamps of the local generation; the sign board beside one of them stands on an original wall line, see Knock-over props).
- After the finish (classic_race): no AI car overlaps the stopped player; two slow and pass it, one (the gap to the wall too narrow) waits behind it.
- Recordings: the s1_upscaler gate refused from 16:46 to 17:12 (retries every 60 s): ShellHost.exe (C:\Windows\System32, PID 774044, running since 15:01:55) holds a GPU context and is not in the gate's desktop allowlist; for one minute another engine was also active. The queue was stopped rather than left unattended or the gate bypassed. Command to record later, unchanged: work/agent_s1_classic/20261203_c7/s1_008/record_c7.py (wall_scrape, car_contact, tumble), then inspect_frames.py.
- The staged installation is unchanged (53 files identical to the verification's after-snapshot).

### 2026-12-03 recordings (pre-knock build, final5 0519bec5...)

- The gate refused from 17:24 to about 18:06: HyperRig.exe (PID 873912, then 880532; <another project> another project's GPU job), then for some minutes this agent's own CPU simulations ("another engine active"). The queue waited (60 s retries) and never bypassed the gate. The wall scrape got a free slot at 17:23; the queue was restarted at 17:55 on a byte-identical copy of the final5 binary (build/classic_c7_final5, same SHA256) so the knock-over build could go to classic_c7.
- sc/docs/videos/20261203_172329_s1_classic_c7_wall_scrape.mp4: the body runs along the concrete wall and the striped barrier, its side against the face, nothing of it through; smoke at the scrape.
- sc/docs/videos/20261203_180715_s1_classic_c7_car_contact.mp4: side by side with an AI car at 4.5-6.5 s; the bodies touch and stay apart, the AI car is pushed off and spins away.
- sc/docs/videos/20261203_180847_s1_classic_c7_tumble.mp4: the body turns about its centre high over the road (10.1-10.7 s), never into the road or the barrier, comes back level just before the landing and lands on its wheels (10.9 s).
- sc/docs/videos/20261203_181020_s1_classic_c7_lamppost.mp4: the c6 same-controller run, the car on the pit-side grass stopped head-on against the street-lamp post at 36 s (the behaviour the knock-over props replace); the post stays outside the body.

### 2026-12-03 knock-over build classic_c7 (final6)

- Runtime SHA256 40eba75d78316a60f01973fa748ad668016e0a13ec2d37608ab9802c6ddb52dc: native unit test 311/311 (20 new: the run found and copied, the originals hidden, a wrong count and a base without foot skipped, the collision world without it, the reach at car height, the fall onto the ground and against a wall 3 m away, bounces and rest, forward and back alike, reset, the spot rule, the speed kept); Python regression 297 tests, 0 failures, 0 errors (work/agent_s1_classic/20261203_c7/final6/).
- MAP1 (19 props made, 0 skipped): street lamps 2 and 3 (highway, lines 1863 and 1897 m) and 63, 64, 67, 68, 69, 70, 105, 106, 108-116 (modern, lines 1124-1812 m), 0.97-6.96 m from the nearest wall line.
- Slowdown: the car keeps 0.95 of its speed per prop it knocks over (KnockProps::kKeep), nothing else changes (no stop, no knockback, no yaw).
- Falls (as logged at rest in the reruns, 39 rest events): tipped 1.27-1.36 rad onto the ground (the modern lamps lie on their arm and head), 1.56 rad (highway lamp 2), against a wall at 1.11 rad (highway lamp 3) and 0.37-0.39 rad (lamp 109, a building 3.9 m away); 1.7-2.0 s from the knock to rest, 2-3 bounces; every measured point at least 0.020 m (the gap) over the drawn ground. One vertex of lamp 109 is reported beyond the wall it leans on (2 of 39 events): the rest test stops within a millimetre of the wall and the log transforms the vertex another way, so this is most likely the contact itself rather than a crossing (an offline check finds no vertex of that lamp beyond a wall or under a surface while it stands).
- S1-008 rerun on final6 (s1_008_knock/, same content and scripts): no failures; car / box / wall / wallBox overlaps 0 in every case (the follower's box-only 16.7 / 12.9 mm before the pole are gone), tyre worst 0.59 mm (tumble; the follower's 56 mm spike is gone, 0.022 mm), tumble unchanged; AI-path traces byte-identical to the verification's; clearance sweeps identical (geometry), as driven >= 4.74 mm; arcade baseline trace identical (2701 rows); the staged installation unchanged (53 files). No AI car reached a lamp in any run; the classic car knocked over 8-10 in the follower runs and 2 in check_grass.
- Same controller (follower alone), c6 / final5 (pre-knock) / final6: c6 command 41.53 / 36.73 / 34.59 -> 47.43 / 39.31 / 48.18 -> 42.03 / 35.04 / 37.91 s; S1-008 command 41.96 / 36.73 / 34.59 -> 48.56 / 43.16 (2 laps in 130 s) -> 42.63 / 39.42 / 37.90 s; taps 38.17 / 35.99 -> 43.97 / 29.96 -> 43.97 / 29.96 (no lamp on its path); autopilot race 41.72 / 34.90 unchanged; follower with 9 AI 42.63 / 35.54 / 34.82.
- Where the remaining differences come from (follower/progress_all.json, follower_cd0/progress_all.json): not the props. From line 1690 m to the line in lap 1 (8 lamps knocked over) the c6-command run takes 5.99 s against c6's 6.05 s. The losses are D2 wall contacts of the drawn outline: at line ~670 m the box stays in contact with the wall (on an original wall line) for 4 steps instead of 2 (75.9 -> 18.8 m/s against 76.1 -> 35.6 m/s), costing 1.1-1.9 s in laps 1 and 3; in the S1-008 command's lap 2 a wall hit at ~1250 m. The wall response repeats per step in contact, as in c6; the wider drawn box keeps it in contact longer. Open point for the owner: whether that is the intended D2 behaviour (laps 1-3 s off c6) or the speed loss should apply once per contact.
- Videos (final6): sc/docs/videos/20261203_181436_s1_classic_c7_knockover.mp4 (the c6 same-controller run, chase camera: each pole takes the hit and starts tipping as the car passes, 9.1-13.6 s); sc/docs/videos/20261203_182005_s1_classic_c7_knockover_orbit.mp4 (the same run from an orbit 14 m out: the lamps tip over about their base along the car's travel, fall with dust at the foot and lie diagonally on the grass on their arm; the highway lamp at the start straight leans on the railing; the car drives on through).
- Process: the pre-knock results were kept in work/agent_s1_classic/20261203_c7/pre_knock/; development builds went to build/classic_c7k.
