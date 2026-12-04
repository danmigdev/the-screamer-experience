# S1 classic driving model in the engine (S1-065)

Created: 2026-12-02 21:36:34. Step 2 of [the S1 original driving model plan](20261202_204005_s1_original_driving_model.md): write the remaster's own player driving model from the behavioural specification (clean room, per [DISTRIBUTION_POLICY](../DISTRIBUTION_POLICY.md) "Reverse-engineered behaviour"). Work in the staging worktree, uncommitted; evidence under sc/work/agent_s1_classic/20261202_2200/.

## Rules

- Only the behavioural specification describes the original. Its evidence and scripts folders and the original executables are not opened.
- Per-car and per-track values are read at run time from a local sidecar that tools/s1_drive_data.py writes from the user's extracted files. Source, tests and fixtures use synthetic values. Behavioural constants of the specification are named constants with their section.
- Owner decisions: left and right turns behave the same (the original's one-sided slide and slide spin are not reproduced); the arcade model stays the default and unchanged; the classic model is chosen with --driving classic.
- CPU only (BelowNormal, affinity 0xF0, one heavy process); no windowed runs, no GPU.

## Steps

- [x] 1. tools/s1_drive_data.py (CARS_DATA records and MAPn.MRK zones to an SI sidecar) with synthetic unit tests.
- [x] 2. src/ClassicDriving.*: planar core (steering, engine and gearbox, brakes, brake lock, heading about the rear axle, grip limit, slide, spin, wall and contact response) and road contact (zones, road edges as walls, height and tilt).
- [x] 3. Race selection: --driving classic|arcade, --driving-data FILE; no fallback; own record key; classic log lines.
- [x] 4. Native unit test tools/test_classic_driving.bat/.cpp.
- [x] 5. Build classic_c1, 17 regression modules + the sidecar tests, headless smoke runs (autopilot lap, corner-1 slide, arcade trace unchanged).
- [ ] 6. Main session: windowed check and guarded videos, then the owner drives it.

## Deferred (TODO in the code)

Wheelspin launch (6.2), rough ground (6.8), crash tumble (6.10), the original car and prop contacts (6.11), manual gearbox (no gear keys), analog steering without easing.

## Log

### 2026-12-02 21:36

Implementation written; unit test 53/53 on synthetic data. Engine check: without the deferred launch the generic car reaches 100/200/300 km/h (HUD scale) in 4.77/10.48/14.77 s against the specification's 5.3/11.0/15.3 s; a numerical check with a launch phase gives 5.17/10.87/15.17 s, so the gap is the launch. Top speed 323.7 km/h (spec 324).

### 2026-12-02 22:15: build classic_c1 and headless evidence

- Build classic_c1 (runtime SHA256 42713979414be1a455c843e7651f17989e005ff535ae2e4fd847e76b2cb16699): 282 Python tests pass (the 277 regressions + 5 sidecar tests), native unit test 53/53.
- Arcade default (no --driving), the baseline autopilot command: trace identical to the C5 baseline (2701 rows, 0.0 m deviation).
- Classic autopilot: lap 41.48 s, 0 wall hits (arcade 40.44 s). It never slides: it plans 22 m/s^2 of lateral acceleration, far under the slide load.
- MAP1 corner 1 (left bend, R ~100 m, line 180-330 m, zone k 0.98): with the Shadow's 3.65 m wheelbase a full-lock slide needs about 49 m/s, so following the line at full throttle does not slide (load ~40 % of the limit). A key-style full-lock tap mid-bend (11.3-11.9 s, 219 km/h on the HUD scale) slides: power cut, outward slide speed 12.75 m/s, body offset -0.107 rad into the bend, 5.7 m outward of the same inputs with k = 0.
- Failure modes refuse to start with a clear error: no data, missing file, wrong version, a sidecar of another track, an unknown model name.
- Observations for the main session: the chase camera follows the drawn body (DriveState.rot includes the body offset), so it swings with a spin; the autopilot also reads the body heading.

## Candidate c2 (2026-12-02 22:01): original controls and the wheelspin launch

Evidence under sc/work/agent_s1_classic/20261202_2215_c2/. Builds on c1 (uncommitted), same rules.

- [x] 1. Classic input path: InputFrame::raw carries the controls unfiltered (keys as a full-scale target, the stick as an axis with the S1 dead zone, brake keys and buttons flagged); only the classic model reads it, so the arcade path (InputFrame::drive, keyboard ramp) is unchanged. The model eases: steering 0.90 / 0.925 loose / 0.94 launch; the stick sets the angle directly while in shape; a brake key ramps in with 0.91 and releases at once; an analog brake maps directly.
- [x] 2. Scripts in classic mode: steer is a key-style target (fraction = that part of the lock), brake a held key ramping toward the value, throttle as given. Autopilot: target steering, direct brake (as c1).
- [x] 3. Wheelspin launch [6.2]: entry when first gear engages above 6000 g rpm, below 2000 units/s, Accelerate held (> 200/1023); 1000 units/s^2, -500 rpm/s, throttle cut, steering base 0.94, heading swing 15 x angle per second (0.3 per frame at 50 fps, made frame-rate independent); ends at 2000 units/s, at 6000 g rpm or when Accelerate is let go. DriveState::wheelspin = launch tread slip / rear wheel radius.
- [x] 4. Unit tests: key steering curve, stick, brake key, launch, mirror scripts with keys and the stick. Trace columns for the classic model (only with --driving classic).
- [x] 5. Build classic_c2, regression set, headless smoke (arcade trace unchanged, classic autopilot lap, corner 1 with a key-only script).
- [ ] 6. Main session: windowed check with a keyboard and a pad, guarded videos.

Not started (later candidates): camera, grass, tumble, contacts.

### 2026-12-02 22:50: build classic_c2 and headless evidence

- Build classic_c2 (runtime SHA256 364b9c5a8c303616ba9179e254845d5dd705537e8cd34f29551478f0b58ddffe): 282 Python tests pass (17 regression modules + the sidecar tests, toolchain check included), native unit test 87/87.
- Unit numbers (generic synthetic car, 60 Hz): held key 63 % of the lock at 0.200 s (0.19 s at 120 Hz), 95 % at 0.583 s, 99 % at 0.883 s (the old keyboard ramp plus the model easing: 0.35 s and 0.73 s; a 0.1 s tap now reaches 41 % of the lock instead of 10 %). Brake key 1 - 0.91^(50 t). Launch: entry 0.433 s at 8501 rpm, 3.906 m/s^2, -500 rpm/s, ends at 7.8125 m/s after 2.03 s; 100/200/300 km/h in 5.18/10.88/15.18 s (spec 5.3/11.0/15.3), top 323.7 km/h. Left/right mirror runs (targets, keys from standstill with a steered launch, stick with a brake key): 0 deviation.
- Arcade default: trace identical to the C5 baseline (2701 rows, 0.0 m, same header).
- Classic autopilot: lap 41.84 s, 0 wall hits (c1 41.48 s; the launch takes 2.0 s to 7.8 m/s at the start).
- Corner 1 with key-only scripts (-1, 0, +1 per 0.1 s): the key-driven car reaches only 47-50 m/s in the zone (the full-lock slide speed is about 47.8 m/s), so the slides are at the limit: a held full-left key at 12.3-12.9 s (198 km/h on the HUD scale) slides from 12.58 s, outward slide speed up to 9.96 m/s, 1.58 m outward of the same keys with k = 0; the steering covered 63 % of the way to full lock in 0.18 s. An earlier key at 11.7 s (195 km/h): 63 % / 95 % / 99 % of the way to full lock in 0.20 / 0.45 / 0.53 s, a brief slide at the end.

## Candidate c3 (2026-12-02 22:32): fixed 50 Hz step, classic chase camera, classic HUD

Evidence under sc/work/agent_s1_classic/20261202_2245_c3/. Builds on c1 + c2 (uncommitted), same rules. Sources: the car-model specification and the feel specification (camera, controls, HUD, launch); the measurable facts are the acceptance targets.

- [x] 1. Fixed 50 Hz step inside ClassicDrivingModel (accumulator, 0.02 s ticks; the published DriveState interpolated between the last two ticks; input = the latest given; ApplyContact moves the core and both snapshots; Reset settles both and empties the accumulator).
- [x] 2. Classic chase camera (src/ClassicCamera.*): near (default) and far views, eased at the ticks, interpolated for rendering, mapped to CameraState; blend between near and far; snap at the start and after resets; key C: near -> far -> the engine's next camera; --classic-camera near|far|engine.
- [x] 3. HUD in classic mode: readout floor(0.017 x speed in units), the model's gear (0 = neutral) and revs / redline for the panel tachometer.
- [x] 4. Accelerate on/off (threshold 200/1023, the launch switch); grid revving before the start (engine only revs).
- [x] 5. Brake lock straight: yaw toward the latest turn side, none without one; brake-lock body angle at the fixed step; body easing in the sin form; spin unwind per step; slide-factor markers tested current-1..current+1 from marker 0.
- [x] 6. Unit tests (synthetic), facts checker with the local sidecar (work folder), build classic_c3, regression set, headless smoke.
- [ ] 7. Main session: windowed check (camera feel, HUD digits, key C), guarded videos.

### 2026-12-02 23:55: build classic_c3 and evidence

- Build classic_c3 (runtime SHA256 73973e95f852c9a2d59394424a9e07d6f45c57ae9959965351c01b9ae8767436): 282 Python tests pass (17 regression modules + the sidecar tests), native unit test 134/134.
- Fixed step: ClassicDrivingModel accumulates the frame time and steps the core at exactly 1/50 s; every step reads the latest input; the published DriveState lies between the last two steps (pose lerp/slerp, line position across the lap's end); ApplyContact moves the core and both steps at once; Reset settles both and empties the accumulator. The engine applies the throttle decided in the previous step [5]. Headless: 50.0 steps per race second; two identical classic runs give identical traces.
- Camera: ClassicChaseCamera (near 1300/300/10.8 deg, far 1700/300/7.2 deg, crash geometry only), yaw to the travel heading base 0.905, pitch/roll with the road 0.905, height 0.5, no position lag, eye 128 units behind, fixed field of view 2 atan(200/256) with the look point at 65 % of the height (view turned up 13.18 deg: the engine's projection is centred, so the frame edges differ from the original's shifted projection). Updated after every step, shown interpolated; snapped at the start and after resets; key C near -> far (blend 0.625 / 0.95) -> the engine's next camera; --classic-camera near|far|engine. Cockpit, crash and end-of-race views not done (engine views kept).
- HUD: readout floor(0.017 x units/s) (top speed reads 340), the model's gear (0 = neutral) and rpm / redline on the panel tachometer through ScreamerScene::onTelemetry; the engine HUD's needle easing is already the original per-frame form.
- Controls: Accelerate on above 200/1023; a full-scale control steers 1023/1024 of the lock; triggers as half axes (dead zone, full beyond 511). Grid: Accelerate revs the engine during the countdown (stepped from RaceSession::Advance), launch at GO.
- Brake lock: no yaw and no body angle without a turn since the reset; otherwise toward the latest turn side; body target 7 x lock x v / vmax x dt x lateral scale; body easing in the sin form; spin unwind per step; markers tested current-1..current+1 from marker 0 at the race start.
- Facts (facts.json, measured with the local sidecar, work folder): 37 pass, 2 fail (CAM-16 frame edges of the centred projection; SLD-01 k 0.7 slides in a narrow window, which the fact's own numbers imply), 1 deviation (CAM-02 keys), 2 checked by code/unit test, 10 deferred (tumble, contacts, cockpit views, end-of-race camera), 1 reference only.
- Headless: arcade default trace identical to the baseline (2701 rows, 0.0 m); classic autopilot lap 41.00 s, 0 wall hits, launch from 0.02 s; camera snapped on the grid (1277.1 units behind, expected 1277.0), mean yaw lag 2.0 deg, car on the optical axis within 0.7 mm; key-only corner 1 (the classic autopilot replayed as 50 Hz key taps, full Accelerate, a held full-lock key 11.24-11.84 s at 52.3 m/s): slide 11.48-11.88 s, slide speed up to 13.0 m/s, body 0.18 rad.
- Note for review: the c1/c2 unit test's "generic synthetic car" carries the Shadow's own record values (top speed, redline, grip, pull, ratios); per the clean-room rule it should be replaced by invented values before a commit (the c3 tests use their own invented car).

### 2026-12-03: c3 test clean-up

- tools/test_classic_driving.cpp: the generic car now has invented round values (top speed 76 m/s, redline 9600 rpm, grip 0.9, pull 1150 rpm/s, ratios 250/175/120/90/65/44), not an original record; the acceleration check asserts this model's own milestones for it (readout 100/200/300 at 4.85/10.40/14.58 s at 60 Hz) and the top-speed rule, and uses the classic readout scale instead of the old km/h scale. Structural checks unchanged (symmetry, k = 0 never slides, easing constants, launch entry/exit, frame-rate independence). Matching the original's numbers stays in the work-folder facts tool. Native unit test 132/132. Engine sources unchanged: classic_c3 runtime stays 73973e95f852c9a2d59394424a9e07d6f45c57ae9959965351c01b9ae8767436.

## Candidate c4 (2026-12-03): the original's automatic test driver (S1-066)

Evidence under sc/work/agent_s1_classic/20261203_c4/. Builds on c1 + c2 + c3 (uncommitted), same rules. Goal: drive the classic model with exactly the automatic test driver that measured the original, so lap times, wall contacts and slides compare like for like. Sources: the specification (heading convention), the brief of S1-066. The reference points are a local data file (original world units), read at run time, never embedded or committed.

- [x] 1. src/ClassicTestDriver.*: reference-point file (CSV x,z,dir, original units and heading convention), the heading conversion (original h = wrap(pi - engine yaw)), follower and taps decisions once per 50 Hz step from the previous step's state.
- [x] 2. Keys through the classic raw-input path: one keyboard-to-raw mapping (ClassicKeyInput) shared by InputDevice and the test driver; ClassicDrivingModel asks an input hook before every fixed step.
- [x] 3. Race: --test-driver follower|taps, --test-ref-points FILE, --test-step-log FILE (per-step CSV); classic only, refused otherwise (arcade, autopilot, script, network); every road-edge contact (corners, side, speeds) and every contact of the scene's contact pass logged.
- [x] 4. Native unit tests (synthetic points): conversion, follower thresholds, taps cycle, counter-steer, back to follower.
- [x] 5. Build classic_c4, regression set, arcade trace unchanged; runs follower 3 laps alone, follower 3 laps with the default opponents, taps 2 laps alone; report.
- [ ] 6. Main session: compare the step logs with the original's traces.

### 2026-12-03: build classic_c4 and headless runs

- Build classic_c4 (runtime SHA256 4bcefb658ed2c3393e31155232404a77385a4d2342812c60fe1dbb51ba6bf28e): 282 Python tests pass (17 regression modules + the sidecar tests), native unit test 168/168 (36 new: conversion, reference points, follower, taps, the hook on the ring road).
- Reference points: the file is sorted by x, not in track order. The check rebuilds the order from x/z only (nearest-neighbour chain) and orients it by the engine's own direction of travel (work folder) or by the better fit (engine log): dir against atan2(dx, -dz) toward the next point: median 0.011 rad, max 0.023 rad (46 of 320 between 0.020 and 0.023); the engine's yaw convention and the mirrored ones do not fit (median 1.5-3.1 rad). In the runs the logged heading h = wrap(pi - yaw) matches the direction of motion between steps (median 0.0005-0.0013 rad).
- Arcade default trace identical to the baseline (2701 rows, 0.0 m); the step log of two identical follower runs is identical.
- follower, 3 laps alone: laps 45.18 / 28.25 / 28.04 s (crossings 45.18, 73.44, 101.48 s from GO; the engine's grid is on its line, so lap 1 includes the launch); 28 road-edge hits (26 right edge); 18 slides (joined within 0.1 s; 26 raw), none in the k 0.6 zone (max load 0.71 of the limit there).
- follower, 3 laps, 9 opponents: 45.18 / 35.47 / 31.17 s; 22 road-edge hits, 9 car contacts; 10 slides.
- taps, 2 laps alone: 43.47 / 28.99 s; 20 road-edge hits (16 left edge); 9 slides (k 1.0: 6, k 0.98: 3).
- Seen in every run: the first road-edge touch at 6.86 s (line 112 m, left edge) coincides with an impact of the scene's contact pass (an object of the remaster's collision mesh) that stops the car from 32.7 to 0.6 m/s; the original's car and prop contacts (6.11) are still deferred.

## Candidate c5 (2026-12-03): the original's contact world (S1-066)

Evidence under sc/work/agent_s1_classic/20261203_c5/. Builds on c1..c4 (uncommitted), same rules. Goal: give the classic model the original's contact world (road area, walls, grass, props, car-to-car), where the c4 same-controller comparison showed the remaster differs most. Sources: spec.md 6.6, 6.8, 6.10, 6.11; spec_feel.md 6.2, 6.3, 6.5; facts WAL/CON; the brief. Owner decision during the work: OpenScreamer (GPL-3.0, decompiled reimplementation, read-only clone) may be read as a behavioural reference; no code copied, ported or mirrored (see "OpenScreamer consulted").

- [x] 1. Sidecar version 2 (tools/s1_drive_data.py, the project's own parsers scrtrack/scr3d/scrmap/scrspl): road = every face of every placed road block in plan view (m) with its corner heights and a rough flag (block name, 4th letter "e"); walls = the layout's wall segments (MMP cell list 3) joined into polylines, each segment with the side the road lies on (measured on the area; the nearest road-direction point, MMP list 2, where equal); checks = the engine's racing line inside the area along the lap, the room beside it, cracks, wall lines against the road edge. The engine refuses version 1 with "regenerate it". Python tests on synthetic .UNR/.MMP/.SPL files written in the documented layouts (8 tests).
- [x] 2. ClassicTrackArea (src/ClassicDriving.*): bucketed on-road test (crossing number, retries at +10/+20/+30 units, smooth over rough), road-face heights (the face plane; of layers the nearest), push-out across the nearest wall segment (by its middle) to 30 units inside on the road side; a point already 30 units inside is not pushed.
- [x] 3. Classic model: the RoadModel::Extent walls are gone; four corner probes (scaled by |cos roll|, |cos pitch|) against the area, largest push, 6.10 response with the wall segment's direction, steering blocked toward a front corner in the wall; wheel heights from the original road faces (a wheel over no face keeps its height; RoadModel only before the first height and without an area); rough ground 6.8: grass load 1000 per front / 600 per rear wheel (signed with the turn, straight = left), steering jitter -63..63 x 0.0008 rad x sqrt(1 - v/vmax) clamped to the lock while a front wheel is on it, body jolts -15..15 units per wheel (drawn body and camera height only, physics slopes without), brake lock with a front wheel on grass -> spin. Pseudo-random draws: MurmurHash3's 32-bit finaliser over the position in whole units and a channel (0 jitter, 1..4 the wheels' jolts), deterministic, stateless (our own design).
- [x] 4. Contacts: the classic car is left out of the scene's contact pass (CarState::ownContacts; scene objects and props no longer slow, push or turn it; the flag survives the scene's reset), and its cosmetic suspension keeps the wheels within their travel of the classic chassis (no climbing on the remaster's kerbs/barriers at the original road edge). Car-to-car (Race.cpp ClassicCarContacts, every fixed step after the walls): two circles per car from the axles (+250 / -150 units), the AI car pushed apart (the player instead if that leaves the area), player knockback 0.21 v and yaw 0.0002 v away from the other car and speed x 0.95 per 1/50 s; the AI car knocked on at 0.5 v (fading 0.955), heading kicked min(0.0001 v, pi/2), or x 0.7 when it ran into the player; ScreamerScene::NudgeCar maps it onto the AI state. AI driving and AI-AI contacts unchanged.
- [ ] 5. Tumble (6.10, feel 6.2): deferred. The crash condition (speed x misalignment with the track direction > 0.3 vmax outside tunnels) is detected and logged (WallContact::crash, step log); it never occurred in the runs below.
- [x] 6. Build classic_c5, native + Python regression, the c4 test-driver runs, comparison.

### OpenScreamer consulted (behaviour only)

port/src/main.c: track_under/on_track and its notes (which pieces count as road, the retries), walls_prepare/nearest_wall/player_walls (wall segments from the layout, nearest by middle, push to 30 units inside, crash check), car_circles/player_hits/cars_collide (circles, separation, responses), the knock-over props note (MAPnOST.SPL), player_contact (wheel heights, grass flags, jolts); port/src/scene.c read_mmp and scene.h (MMP lists 2 and 3); port/src/drive.c (brake spin on grass, steering jitter, grass load, drive_hit_wall); port/src/mesh.h (the surface letter, the face list). Where it disagrees with the specifications:

- Wall lines: spec.md 1.1/6.10 [I] and spec_feel 6.5 name MAPnOST.SPL; OpenScreamer: its nodes are knock-over props (one per node, kind = an OSTACLES row of MAPnDAT.DTR) and the walls are the MMP's wall segments. The data agrees with OpenScreamer (MAP4 and MAP5 carry a copy of MAP1's OST file; MAP1's runs along the asphalt/grass boundary, not at the area's edge). c5 uses the MMP segments; every segment middle lies within 0.75 m of the road on its road side on all 12 tracks.
- Push: the specification says "30 units on the other side of the line"; OpenScreamer only pushes inward (its own documented departure: wall chords inside bends). c5 pushes to 30 units inside on the measured road side. The car moves by the largest push vector (spec); OpenScreamer takes the largest x and the largest z separately.
- On-road retries: spec_feel 6.5 "nudged by (+10, +10), retried up to three times" (4 tests); OpenScreamer tries 3 times (0, +10, +20). c5 follows the specification.
- Car contact yaw: spec_feel 6.3 "toward the opponent's side [sign I]"; OpenScreamer turns the nose away from the other car. c5 turns away. Knockback: spec.md "0.21 v, or 5000"; spec_feel and OpenScreamer 0.21 v, no cap: c5 has no cap. Player speed loss in contact: OpenScreamer drive_damp(90), the specification 0.95 per 1/50 s: c5 keeps the specification.
- Crash direction: OpenScreamer uses the nearest road-direction point; c5 the engine's racing line at the car (same intent).

### 2026-12-03: build classic_c5 and headless runs

- Build classic_c5 (runtime SHA256 d014eb71ec305ab53543a777e4402207bf958922ac018f8c008233de46fa5cf6): 285 Python tests pass (17 regression modules + 8 sidecar tests), native unit test 214/214 (new: area, retries, heights, push-out, walls in the model, rough load/jitter/jolt/brake spin, circles, car contact, sidecar v2 and the v1 refusal).
- Sidecar MAP1: 6636 road polygons (352 rough), 48 wall polylines (486 segments); all 10 racing lines on the area (the .scrm's 10 paths too); room beside the engine line 3.5 / 7.5 m minimum, road width 23.75..32.25 m, no cracks; every c4 follower position on the area. All 12 tracks generate (MAP5I: opponent line 5 cuts a corner, reported, not refused); verge heights match the .scrm vertices (1067 of 1083 within 5 cm).
- Arcade default trace identical to the baseline (2701 rows, 0.0 m, same header); the step logs of two identical follower runs are identical; body check PASS in every run.

| MAP1, same controller | original | c4 | c5 |
|---|---|---|---|
| follower 3 laps alone: laps (s) | 35.88 / 37.62 / 37.23 | 45.18 / 28.25 / 28.04 | 37.94 / 33.91 / 31.92 |
| wall contacts | 18, mostly hard outer-wall hits at corner exits (e.g. 19083 -> 12893 units/s, knockback 2600-4400) | 28 road-edge hits (RoadModel extent), median 92 % speed kept | 27 (26 right, 26 over 12000 units/s), median 84 % kept, e.g. 19306 -> 12514 (knockback 2902), 19558 -> 13384, 19229 -> 12312 |
| slides (joined 0.1 s) by k | 1.0: 3, 0.8: 3, 0.6: 8, 0.98: 1; brief: 17 brief k 0.6 slides, each with a front wheel on grass (+1900..3000) | 1.0: 6, 0.8: 5, 0.98: 7, 0.6: 0 | 1.0: 8, 0.8: 3, 0.98: 1, 0.6: 18 (all grass-induced, front wheel on grass, grass load 3200) |
| scene object / prop hits | props knocked away, player not slowed | engine object at 6.87 s (32.7 -> 0.6 m/s) and near 21.8 s | none (0 environment contacts) |
| brake spin on grass | yes (3.6 s) | - | none: the test driver never brakes (unit-tested) |
| follower 3 laps, 9 opponents | - | 45.18 / 35.47 / 31.17, 9 car contacts | 39.65 / 33.76 / 32.94, 34 walls, 2 car contacts (one each way) |
| taps 2 laps alone | 38.92 / 32.52 | 43.47 / 28.99 | 36.32 / 28.12, 9 walls (median 72 % kept), slides 1.0: 7, 0.98: 4, 0.8: 1 |

Remaining gaps and likely causes: laps 2-3 are still 4-5 s (follower) and 4 s (taps) faster than the original, with more wall contacts (27 vs 18) that cost less each; the c5 car runs further out (lateral down to -4852 units against c4's -3210) and sits on the verge with all four wheels (grass load 3200, original 1900-3000). Candidates: the wall geometry used (inward-only push, largest push vector, nearest segment by middle) against the original's per-axis push; the original's variable frame time and its 50-fps table overrun (spec 3); the crash tumble (never triggered here); the drawn-body/grass jolt timing. The first lap is 2 s slower (the remaster's grid is on the line, the launch counts). Not tuned to the lap times.

- [ ] 7. Main session: windowed check (walls, grass shake, car contacts), guarded videos; decide the open differences above.

## Candidate c6 (2026-12-03): the race's end, the contact rules the measurements decide, the crash tumble (S1-066)

Evidence under sc/work/agent_s1_classic/20261203_c6/. Builds on c1..c5 (uncommitted), same rules. The owner drove c5: "much better but not quite 100% the same". Sources: the runtime measurements of the original under DOSBox (agent_s1_runtime/20261202_2345: frames.csv of the follower and taps runs), spec.md, spec_feel.md/facts, OpenScreamer read as a behavioural reference (no code copied, ported or mirrored; copy check below).

- [x] 1. The race's end: after the line the classic car is not handed to the autopilot. Accelerate off, the brake held as a brake key (the model ramps it to full with 0.91 per 1/50 s), the steering stays the driver's (player, test driver, autopilot) (ClassicRaceOverInput). Measured: after the line the original's throttle is 0 and its brake rises 0.17, 0.38, 0.53 ... 0.998 (a key ramping to full; OpenScreamer requests 0.4, which its key path also ramps to full), the car stops 1.43 s after the line from 7445 units/s, the test driver's keys keep acting. c6: stopped 1.33 s after the line from 7487 units/s.
- [x] 2. The checkpoint clock (ClassicCheckpointClock, single player): 15 s at the green light; at the line (marker 0: the first time, then after every other marker of the lap) and at a checkpoint (a marker with flag 2, once per lap) what is left / 5 + the track's bonus time; it stops at the finish. Measured: 9.70 -> 41.94, 6.08 -> 41.21, 3.61 -> 40.72 s at the line crossings = left / 5 + 40 s: the NORMAL difficulty's file B (TRACK_DATA bonus_time 40; OpenScreamer notes: difficulty = the data file's letter, NORMAL the default). Out of time: Accelerate off (spec.md 6.1 and OpenScreamer); stopped (below 1 unit/s) the race is over for the car: the brake as after the line, TIME OVER on the HUD, results. The HUD's countdown shows the clock in classic mode. Not measured on the original (no time-out in the runs); spec.md's "brake held at half after time-out" is read as OpenScreamer's brake request once out of time and stopped.
- [x] 3. Sidecar version 3 (tools/s1_drive_data.py): per car the model's wheel anchors (MAPnH/AUTOnn.3DX tyre parts), per zone the checkpoint flag, the bonus time per difficulty file A..E, the layout's road-direction points (MMP list 2, the same 320 points as the measured reference points; turned round on the reversed tracks MAPnI, as the original adds pi there). The engine refuses versions 1 and 2 ("regenerate"). All 12 tracks generate.
- [x] 4. Corner probes at the original model's wheel anchors. The remaster's drawn Shadow has a half track of 1.150 m, the original model 226 units (0.883 m, spec.md: track 452). Measured: at all 28 wall frames of the original's follower run the front-right probe at 226 units lies 17..30 units inside the sidecar's wall line (the 30-unit push: geometry and push rule reproduce the original exactly); at 294 units it lies 24..49 units beyond it. The classic geometry (turning, probes, rough-ground wheels, wheel heights) now comes from the sidecar's anchors (Race.cpp).
- [x] 5. A wall hit ends the slide but keeps its speed (measured: through every wall contact of a sliding car the slide speed falls by 0.90 per frame, 1508 -> 1357 -> 1222, and keeps carrying the car outward; OpenScreamer clears the slide's target, the drift and the lock, not the slide speed). spec.md's "slide cleared" read as the slide state.
- [x] 6. The distance run in a step is the last step's speed before that step's walls (spec.md 5: the original moves the car first in a frame, with the frame before's motion). Measured: in 19 of the 21 frames after a wall hit of the follower run the distance covered matches the speed before the hit (move_fit.txt). Effect: the original's 2-3 hit frames per hard wall contact.
- [x] 7. Crash tumble (spec.md 6.10, spec_feel 6.2, facts WAL-04; the trigger also in OpenScreamer): at a wall hit, speed x misalignment with the nearest road-direction point (folded to 0..90 deg) over 0.3 vmax outside tunnels replaces the wall response: speed x 0.6, heading set to the track direction, slide/spin/body cleared; the drawn body thrown up (3000 units/s, gravity 6000, pitch and roll 12 rad/s fading 0.985 per 1/50 s; at each landing level, 40 % bounce, pitch -1, roll -+0.6 rad/s); the fourth landing ends it (air 1.0/0.4/0.16/0.08 s, total 1.64 s; peak 750 units). Meanwhile no throttle, the steering frozen and not turning the car, no grip check, walls push only, no car contacts. The crash view (D 1400, up 100, 7.2 deg) blends in and the view before it blends back. No tumble occurred in the measured runs (original and c6); scripted runs steering into corner 1 tumble (crash_check/).
- [x] 8. The drawn body of the classic car follows its chassis frame (ScreamerSuspension.cpp: the springs act on the wheels' offsets only), as the original draws its body on its road faces; the tumble throws the whole car (DriveState::thrown).
- [x] 9. Test driver: steering keys only in the car's normal state (not launch, spin, tumble), as controller.md; after the finish it keeps driving under the end controls; step log columns clock and tumble_height, state T.
- [ ] 10. CAM-16 (frame edges of the off-centre projection): not done. The engine's projection is built from CameraState::fovY in the main renderer, the vegetation culling, the effects' focal length, the HUD's name tags, the ray-traced passes and the upscaler's camera data; an off-centre frustum for classic mode would have to reach every one of them (or the raster and the ray-traced/upscaled images disagree). The c3 tilt keeps the car at 65 % of the height with the original's focal length; the frame edges differ by the tilt.

Not changed (evidence does not decide): per-axis push (OpenScreamer) against the largest push (spec): every measured hit had one probe in the wall. On-road retries (+10..+30 spec, 0..+20 OpenScreamer): no measured frame tells them apart. Position truncation to whole units [spec 2]: under 1 unit per frame.

### 2026-12-03: build classic_c6 and headless runs

- Build classic_c6 (runtime SHA256 5f04f23887f0975b1cd6a559d4ea43a6cfa0d10c3e052213e7a60a0902f28905): 287 Python tests pass (17 regression modules + 10 sidecar tests), native unit test 251/251 (new: tumble phases and controls, crash trigger/tunnel/glancing, checkpoint clock, race-over controls and brake ramp, slide kept at a wall, sidecar version 3 and the refusal of version 2).
- Arcade default trace identical to the baseline (2701 rows, 0.0 m, same header); the step logs of two identical follower runs are identical; body check PASS in every run.
- After the build only test fixtures (invented bonus times instead of values equal to MAP1's) and the reversed tracks' road directions in tools/s1_drive_data.py changed (the MAP1 sidecar is byte-identical); native unit test 251/251 and the 10 sidecar tests rerun and pass.

| MAP1, same controller | original | c5 | c6 |
|---|---|---|---|
| follower 3 laps alone: laps (s) | 35.88 / 37.62 / 37.23 | 37.94 / 33.91 / 31.92 | 41.53 / 36.73 / 34.59 |
| hard wall events (>12000 units/s, s > 0.15): count, hit frames per event, speed kept | 10, 2.2, 0.447 | 13, 1.08, 0.670 | 11, 1.73, 0.572 |
| all wall events / hit frames | 15 / 28 | 26 / 27 | 21 / 32 |
| slides by k (joined 0.1 s) | 1.0: 3, 0.8: 3, 0.6: 8, 0.98: 1 | 1.0: 8, 0.8: 3, 0.6: 18, 0.98: 1 | 1.0: 3, 0.8: 4, 0.6: 17 |
| follower 3 laps, 9 opponents | (the original run had its opponents) | 39.65 / 33.76 / 32.94 | 38.18 / 31.08 / 35.24 |
| taps 2 laps alone | 38.92 / 32.52 | 36.32 / 28.12 | 37.74 / 35.99 |
| after the line | throttle 0, brake to full, stopped 1.43 s after (7445 units/s) | autopilot drives on | throttle 0, brake to full, driver steers, stopped 1.33 s after (7487 units/s) |

Per segment (profile.py, the measured reference chain, 16 bins): lap 2 of the follower now follows the original within 0.2 s per bin except at the k 0.8 bend (bin 10: one hit instead of two). The remaining lap differences come from where the car meets the walls: on the long straights the follower holds no key and the heading stays where the last correction left it inside the +-0.035 rad band (lap 2 bins 13-18: err -0.027 original, -0.011 c6), which moves the car 1-2.5 m sideways before the next bend and changes the next wall contact. The remaster's lap 1 starts from its own grid (16000 units further on, standing): not comparable with the original's first timed lap.

- [ ] 11. Main session: windowed check (the end of the race, the clock and TIME OVER, a crash tumble and the crash view), guarded videos; the owner drives c6.
- Measurements that would decide the open points (owner's DOSBox, not run here): a time-out (hold no key from the green light, and once rolling: the brake and throttle after zero); a crash (steer into corner 1's outer wall at speed: speed before/after, heading, the air phases); a wall hit with two probes in the wall (per-axis or largest push).
