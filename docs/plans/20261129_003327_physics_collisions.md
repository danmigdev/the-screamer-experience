# Accurate collisions (car-car, car-environment)

Branch `feat/physics` (worktree `wt/physics`).

## Scope (rescoped by the user)

"The game is arcade and the driving is fine as it is; only the collisions are not accurate."
The kinematic/arcade driving of ScreamerScene stays as it is (speed targets from curvature and
banking, slip/roll/pitch visuals, racing lines). No rigid-body vehicle, no tyre model, no
`--kinematic` switch. The work is accurate collisions only:

1. Car-car: real footprint per model (oriented box from the body + wheel bounds), no
   interpenetration (grid, overtaking); arcade-plausible response: separation along the
   contact normal, impulse with light restitution and friction (mass ratio), yaw kick for
   offset hits, sideways bumps that move the lateral offset. Racing manners (follow, edge
   away) use the real shapes.
2. Car-environment: collision set from the track mesh (steep faces near the racing lines,
   2D grid), cars kept out of walls, barriers, rails, buildings, objects; scraping with speed
   loss by impact angle, small bounce on hard hits, AI recovers to its line. Car height and
   tilt from the road surface under the wheels (no sinking/floating off the line).
3. Contact events (src/Contacts.h, shared byte-identical with the effects and damage agents):
   `ScreamerScene::Contacts()` = contacts of the last Update() (all substeps), one per car
   per contact per simulation step.
4. Cheap, deterministic at the 120 Hz step; substeps so nothing tunnels at 70 m/s.
5. Verification: `--crash-test` scenario (videos/screenshots), grid start without overlaps,
   normal AI lap of MAP1 (about 43 s), contacts per lap logged.

## Design (as built)

### Collision world (src/CollisionWorld.h/.cpp), built at load from the track mesh

- Only triangles within 30 m (xz) of a racing line are kept (cells marked around the lines),
  uniform xz grid (4 m cells) for each set.
- Surface set: faces with |normal.y| >= 0.6. `SurfaceHeight(x, z, yRef)`: the face closest to
  a reference height (bridges and tunnel ceilings are not picked).
- Wall set: steeper faces, measured by their height at one position along them (largest
  vertical chord, not the y range): seam skirts of banked planes climb with the road but are
  centimetres tall. Not walls:
  - faces under 5 cm; thin faces (< 12 cm) whose corners lie on the road (+-15 cm: skirts,
    kerb lips, layered roads); thin faces above the road (rails) stay walls;
  - alpha-tested faces (pattern 6) whose texels are mostly transparent;
  - what the original drivers go through: faces a racing line crosses 0.3-1 m above it, and
    materials with >= 25% of their steep faces crossed (the road texture of skirts and
    seams on every map; the light shafts of MAP4's street lamps, 42% crossed; real wall
    materials are below 14%).
- Car vs wall ("slab" test): the car is a box on its road plane; a wall triangle is clipped to
  the body band (0.22 m to roof, along the car's up), projected onto the road plane and
  tested against the footprint (2D SAT). Push: the face normal when within 0.15 m of the
  shallowest axis (no snagging on seams); the car's lateral axis when a face across its path
  only clips the footprint's side by < 0.2 m (end faces of structures flush with a wall,
  pillar corners: pushed sideways, not stopped). Contact point = centroid of the overlap.
- Room to the walls (`SideRoom`): consecutive 2 m slabs across the road along every line, the
  nearest wall part left and right at body height measured from the road profile across the
  slab (cross slopes, banked curves without bank data; a step > 0.3 m is an obstacle).

### Car contacts (src/CarCollision.h/.cpp)

- `CarBody` = footprint box + mass, yaw inertia, velocity, yaw rate; independent of how the
  car is driven. `ResolveContacts()`: car-car SAT of the oriented footprints (level check for
  bridges), contact point = centroid of the overlap, impulse with restitution 0.25 and
  friction 0.3 on planar rigid bodies; car-wall impulse with restitution 0.2 and friction
  0.35; position correction split by inverse mass, 4 iterations. Impact above 2 m/s closing
  speed (type 0/1), scraping below (type 2). `FootprintGap()` for the grid check.

### ScreamerScene hooks (src/ScreamerCollision.cpp holds the code)

- Footprints from the body and wheel bounds (body parts > 2 m beyond the wheels ignored:
  MAP4's night bodies carry 15 m headlight beams); mass ~70 kg/m^2 of footprint (the models
  are ~1.5x real size: 1100-1460 kg), box yaw inertia.
- `PlaceCar`: chassis from s / lateral / slip + contact yaw, on the surface under the four
  wheels (height and tilt from a plane through them).
- `Advance(dt)` per 120 Hz step: substeps so no car moves more than 0.35 m (max 8); each
  substep = AI `Step` + `PlaceCar` + `Collide` (bodies from the chassis frames, velocities
  from the motion since the previous substep, `ResolveContacts`, `ApplyContactResponse`:
  push -> s / lateral, dVel -> speed (rebound down to -6 m/s) / sideways slide, dYawRate ->
  heading deviation). Events merged per step (per pair; per wall normal cluster).
- `SettleContact`: sideways slide decays at 9 m/s^2, yaw deviation on a damped spring (the
  driver catches it), speed scrubbed when turned across the path.
- `RacingManners`: real footprints, relative motion over 0.8 s (longer when closing fast):
  edge away from a car that will be alongside, the car behind (judged from both lines)
  follows when it cannot clear; room to the walls ~1 s ahead for the footprint as turned;
  quick reaction (0.3 s) for traffic and walls, 1.5 s back to the line.
- `ResetCollisions`: racing lines, crash-test setup, chassis placement, start-grid check
  (smallest footprint gap, cars touching a wall) logged.
- Statistics per lap of the followed car and in total: car-car / car-wall impacts and
  scrapes, physics and contact-pass CPU time; `--verbose` logs every impact and every scrape
  start (0.3 s without contact).
- main.cpp: `--crash-test`, `--sim-only S` (simulation alone, no window or GPU).

## Steps

1. [x] Mesh analysis (walls, surfaces near the lines) - Python probes.
2. [x] CollisionWorld: grids, surface query, wall slab test, room to the walls.
3. [x] Car footprints, car-car and car-wall resolution, events.
4. [x] Hooks in ScreamerScene (state, substeps, surface placement, AI manners with shapes).
5. [x] `--crash-test`, `--sim-only`, logs (contacts per lap, physics cost).
6. [x] Verify MAP1 laps, grid, crash test videos, banked section, other maps.
7. [x] Report.

## Results (2026-11-29 01:50)

Headless (`--sim-only`), followed car 0, branch vs the kinematic baseline (b7f336a + the
same `--sim-only` hook, built in work/agent_physics/base):

| Map  | Laps (branch)              | Laps (baseline)        | Car-car impacts | Wall impacts | Start gap |
|------|----------------------------|------------------------|-----------------|--------------|-----------|
| MAP1 | 43.07 / 40.12 / 40.13 s    | 43.05 / 40.13 / 40.13  | 20 in 135 s     | 0            | 6.86 m    |
| MAP2 | 68.22 / 65.47 s            | 68.38 / 64.42          | 6 in 150 s      | 0            | 5.49 m    |
| MAP3 | 79.65 / 77.65 s            | 79.52 / 77.12          | 28 in 150 s     | 0            | 1.10 m    |
| MAP4 | 79.08 s                    | 79.30                  | 21 in 150 s     | 0            | 4.12 m    |
| MAP5 | 149.83 s                   | 150.48                 | 21 in 150 s     | 0            | 3.13 m    |
| MAP6 | 99.92 s                    | 99.92                  | 10 in 150 s     | 0            | 7.31 m    |

Laps without traffic are unchanged; differences of up to ~1 s come from traffic (cars follow
instead of passing through each other). Most car-car contacts happen in the pack of lap 1.
No wall impacts or scrapes in normal racing on any map. Deterministic (same contacts every run).

Physics CPU cost (MAP1, 10 cars, 3 laps, uncontended): ~0.21 ms per 60 Hz frame = ~0.1 ms per
120 Hz step (2 substeps at racing speed), of which the contact pass ~0.05 ms per frame. Load:
collision world 70-260 ms, wall room 10-20 ms per map.

Crash test (MAP1, `--crash-test`): rear-end with offset at 37.7 m/s closing (both cars yaw,
the hitting car ends sideways on the barrier), T-bone at 39.6 m/s (the parked car is shoved and
slides sideways), car into the left wall at 16 deg (bounces, then hits the base of a building
at the wall line and spins), side swipe at 6-9 m/s (no interpenetration, the right car pushed
to the barrier). Videos: work/agent_physics/crash_follow0.mp4 (rear-end), crash_follow3.mp4
(T-bone), crash_follow2.mp4 (wall), crash_follow5.mp4 (side swipe); contact sheets
sheet_crash*.png. Race start: race_start_follow2.mp4 / sheet_race_start.png. Banked section:
banked_car9.png (crease of the bank, formerly a 41 m/s skirt hit), banked_car0.png.

15 s videos (1920x1080, 60 fps) in docs\videos (git-ignored),
checked on frames at 2 / 7 / 13 s:
- 20261129_0148_physics_crash_rear_end.mp4 (chase, car 0 into the parked car, ends on the barrier)
- 20261129_0148_physics_crash_rear_end_orbit.mp4 (orbit around the parked car: the impact head-on)
- 20261129_0148_physics_crash_tbone.mp4 (chase, car 3) and _crash_tbone_orbit.mp4 (orbit, car 4)
- 20261129_0148_physics_crash_wall.mp4 (chase, car 2 into the left wall and a building base)
- 20261129_0148_physics_race_pack_contacts.mp4 (normal race from 6 s, car 2 and car 3 rubbing)

## Round 2 (2026-11-29, CPU phase): wheels in the asphalt, glitchy collisions

User: "si vede che la fisica delle collisioni e' ancora glitch. le ruote entrano nell'asfalto".
Scope kept: the arcade racing-line driving stays; this round fixes what reads as a glitch.
CPU only (another agent had the GPU): measured and verified headless; screenshots and
videos are deferred to the GPU turn below.

### Instrumentation

- `--physics-trace FILE` (src/PhysicsTrace.cpp): every Update() appends, per car, the state,
  the chassis frame, the body matrix as drawn and the measurements below (binary, field
  names in the header):
  - tyres: the tread ring of each tyre (both edges and the middle, +-45 deg around the
    bottom; radius and tread from the tyre mesh, the wheel matrix as drawn) against the road
    face nearest to the tyre's bottom: deepest point below the asphalt, road step under the
    tread, face normal, suspension travel, on the ground or not;
  - car vs car: convex outline of the drawn body (body + wheels), both cars projected on the
    plane across their mean road normal, SAT depth; the footprint boxes too;
  - car vs walls: the same outline against the wall faces in the body band
    (`CollisionWorld::OutlineWallDepth`); the box too;
  - contacts of the frame, strongest closing speed, substeps.
- `--physics-legacy`: the round-1 behaviour in the same binary (rigid road plane, wheels fixed
  to the chassis, lateral moves without heading, racing lines as exported). It reproduces the
  round-1 runs exactly (same lap times and contacts on all six maps) and is the "before" of
  every comparison here and of the GPU turn.
- tools/physics: `ptrace.py` (reader, statistics: penetration mean / p95 / max and where,
  overlaps with depth, duration, episodes per car-minute, jitter as sign-alternating
  residuals per car-minute, one-frame snaps = two opposite second differences in a row,
  sideways kicks, crabbing), `compare.py DIR_A DIR_B` (tables), `plots.py`, `section.py`
  (CPU preview: vertical sections of the track mesh through the tyres with the tyres and the
  body as drawn), `topview.py` (outlines, boxes and walls from above), `scrm_read.py`.
- Runs: all six maps, 3 laps of the followed car (130 / 210 / 245 / 245 / 460 / 310 s), 10
  cars, and `--crash-test` 25 s; traces in work/agent_physics/r2/b0 (before) and a12 (after).

### Measured glitches and causes

- Tyre radius vs wheel centre (all maps share the cars): the round tyre's radius is 2-9 cm
  larger than the wheel centre height, so at rest every tyre is that far in the road:

  | model | front r / centre (m) | rear r / centre (m) | static penetration front / rear |
  |---|---|---|---|
  | 0 | 0.403 / 0.367 | 0.493 / 0.426 | 36 / 67 mm |
  | 1 | 0.467 / 0.434 | 0.590 / 0.520 | 33 / 70 mm |
  | 2 | 0.443 / 0.414 | 0.481 / 0.438 | 29 / 43 mm |
  | 3 | 0.494 / 0.453 | 0.547 / 0.453 | 41 / 94 mm |
  | 4 | 0.457 / 0.426 | 0.502 / 0.426 | 31 / 76 mm |
  | 5 | 0.457 / 0.422 | 0.448 / 0.426 | 35 / 22 mm |
  | 6 | 0.489 / 0.445 | 0.583 / 0.535 | 44 / 48 mm |

  feat/glitch-fixes (8c86673) measured the same in the exporter ("3-9 cm too big") and now
  exports the round tyre with radius = wheel centre height. The hub discs are squares with a
  round picture (visible radius = centre height): they never reach below the tyre.
  This round reads the radius from the tyre mesh, so it is right with either export.
- Dynamic: (1) the rigid plane through four points leaves the twist of the road under the
  wheels; (2) banked curves without bank data (MAP2, MAP3, MAP5, MAP6): the road under the
  wheels was searched around the racing line's flat plane (+1.5 / -2.5 m); at the edge of the
  room the uphill road was outside that window, the fallback height tilted the chassis the
  wrong way: tyres 1-1.5 m inside the road on one side (car 9 of MAP5 at 35-37 s, car 3 at
  22 s; sheet contact_sheet_wheels_map5_banked.png); (3) kerbs and steps under the edge of the
  tread (one sample on the tyre's centre line).
- Shake: height, roll and pitch alternating every frame (6-34 per car-minute, p99 4-11 mm /
  0.1-0.3 deg): the rigid plane follows the road faces under four points at once.
- Lateral shake (+-4 cm at 60 Hz, MAP3 car 8 at 43.6 s, crash cars 3 / 4 after 4 s): with a
  car dead ahead the driver chose its side from the sign of its own offset, crossed its line,
  chose the other side, every step. The same offset flicker when a car sits at the edge of
  the anticipation window (crowded on / off every step).
- Snaps: MAP5 racing lines 7-9 fold back for one point near their start (0.9 m jumps back and
  forth, 6 deg yaw snaps, every lap). Speed and yaw jitter from a follow speed that switched
  on / off every step.
- Crabbing: moves across the road (traffic, back to the line) without heading change, up to
  ~10 deg between the motion and the nose, 1-2.6% of the frames over 5 deg.
- Bodies: the solved footprints never overlap; the drawn outlines did by up to 38 mm (54-156
  frames per race on MAP4-6) where the body lean put the upper body over the footprint; no
  drawn body inside a wall on any map.
- From the coordinator (integration, the player's arcade car): a contact while airborne left
  the yaw kick undamped. Here the same path exists for a car without a driver (crash test
  before its driver takes over): the yaw rate was not damped until the hard 92 deg stop, where
  the spin ended in one step.

### Fixes (as built)

- Suspension (src/ScreamerSuspension.cpp), the drawn pose only: per corner the tyre (radius
  and tread from its mesh) stands on the highest point of the road under its tread: 21
  samples (both edges and the middle x 7 points along the lower arc, +-0.75 r) in the road
  faces gathered once per tyre (`CollisionWorld::GatherSurface`; the top layer under each
  sample, `SurfaceTopIn`, else the face nearest to the chassis plane, see round 2b), the wheel
  centre at that height plus sqrt(r^2 - w^2). The
  body: least-squares plane through the four corners' heights minus their rest heights is
  where the springs pull; heave, pitch and roll follow it as spring-dampers (2.0 / 1.7 / 2.0
  Hz, damping 0.7) in world terms, with the target's rate followed without lag as long as it
  changes smoothly (50 m/s^2, 12 /s^2): slopes and banking have no lag, kerbs, seams and crests
  move the wheels at once and the body after them. Travel: bump stop 8 cm (the body is
  lifted), full droop 12 cm (the body is pulled down as far as the other bump stops allow; a
  road twisted more than that leaves the tyre in the air). Body = face * lean * suspension *
  chassis (pitch / roll about 0.55 m, the lean pivot); wheels at their own heights in the
  chassis frame. Runs once per 120 Hz step after the contact substeps, for every car
  (external cars too: their wheels find the road under their pose).
- PlaceCar: the road under the four wheels is the face nearest to the car's own road plane of
  the last placement (the line's plane only for the first placement or after a jump > 5 m).
- Racing lines: kinks sharper than 12 deg between 1 m segments (MAP5 lines 7-9, 1 point each)
  are replaced with the straight run between the points 6 before and after
  (`CleanRacingLines`, log "Racing lines: N with folds smoothed").
- Driver (`SteerToLateral`, `DriverManners`, `RacingManners`): the lateral motion is the
  round-1 first-order law (its reaction times are what keeps contacts low: second-order and
  acceleration-limited variants doubled the car-car contacts and put cars into walls); the
  heading turns with the speed across the road (smoothed 0.2 s, at most 20 deg, as if below
  8 m/s), so the footprint turns too. A car dead ahead is taken on the other side than the one
  the driver is on or moving to. Crowded (quick reactions) holds 0.4 s; during the hold a
  step that is not crowded keeps the offset (0.2 m further from the walls than the room) instead
  of pulling back to the line. The follow speed applies at once and is released at 12 m/s^2.
  A contact that pushes the car against its move across the road stops that move (the heading
  stays: it goes to the contact yaw the driver straightens).
- SettleContact: without a driver the spin decays at 1.5 /s; beyond 1.2 rad the spin towards
  the 1.6 rad stop is braked at 12 /s.
- `BuildTrackCollision(vertices, indices, track, atlas, atlasW, atlasH, carHalfWidth,
  lineHeights, cleanLines, paths, world)` (static): cleaned lines, collision world and wall room
  (per line up to `lineHeights[i]`) from its arguments only, callable per course leg on a loader
  thread (`CollisionWorld` instances are independent; queries use per-world scratch).
- `TyreContactHeight(car, wheel)`: bottom of the tyre over the chassis frame (0 on a flat road),
  for the tyre effects. `--orbit R H`: orbit camera radius / height (low wheel close-ups).

### Regression fix (round 2b): MAP3 wall contacts

The first round-2 build (7e0b209) had 3 wall impacts and 1 scrape on MAP3 in normal racing
(round 1: none). A debug build logged the racing manners of the last second before each wall
contact (car 8 of MAP3, both places):

- s 2485 (laps 1 and 3, 2.6 m/s): the car came back to its line from -1.8 m at the 1.5 s pace
  (no traffic, "not crowded") while the room the walls leave narrowed ahead of it; it was
  outside that room (lateral -0.50 m, room from -0.22 m) when its rear touched the wall. The
  same logic was there in round 1; round 2's traffic left car 8 off its line at that place.
- s 6631 (lap 3, 26.7 m/s): a car on its right pushed it left (asked offset -3.0 m every other
  step, held in between); the room said 4.3 m, but the room was measured in a band up to 1.4 m
  over the road, and an octagonal post whose faces start above that stood 1.3 m left of the
  line: car 8's roof is 1.63 m (sheets/top_map3_wall_before_fix.png).

None of the six round-2 changes alone was the cause (switching each off moved the hits around:
the races are chaotic); the holes were in the room logic, now fixed:

- Wall room per racing line up to the roof of the car that races it (+5 cm, at least 1.4 m;
  `BuildTrackCollision(..., lineHeights, ...)`). Measuring all lines up to the tallest roof
  (2.41 m) was tried and dropped: overhead structures then closed the room over a low obstacle
  car 2 must go round (10 wall impacts).
- A car outside (or within 10 cm of the edge of) the room the walls leave gets the quick
  reactions (crowded, 0.3 s) to get back in.

Also in this round, visual only (the simulation, contacts and laps are unchanged by them):

- Tyres: 21 samples per tyre (+-0.75 r along the arc, 7 x 3) and the top layer under each
  sample (`CollisionWorld::SurfaceTopIn`: the highest face from 0.5 m under the chassis plane to
  0.8 r over it, faces over 100 m^2 left out: MAP2 has a 370 m^2 terrain plane 0.3 m over the
  road), then the face nearest to the plane. A kerb, a ramp edge or a pavement over a road that
  runs on under it carries the tyre (the nearest face was the hidden road).
- Acceleration lean near other cars: the drawn roll / pitch fade to a quarter as two footprints
  close in from 30 cm (out in ~30 ms, back in ~0.3 s): drawn bodies side by side no longer
  overlap (MAP6 had one 30 mm episode). Widening the footprints by the lean instead was tried and
  dropped: it changed the traffic (MAP5 lap 1 +1.7 s).
- A smoothed lateral speed (60 ms) against the 5-13 cm lateral stairs in traffic was tried and
  dropped: any lag in the lateral law doubles the car-car contacts (MAP2 52 / 743, MAP3 53 / 660).

### Results (before = `--physics-legacy`, after = round 2b; same binary and trace code)

Tyres, depth below the road over all tyres and frames (the 1500 mm maxima are the search
window: the real depth was 1-1.5 m):

| before / after | MAP1 | MAP2 | MAP3 | MAP4 | MAP5 | MAP6 | crash |
|---|---|---|---|---|---|---|---|
| mean (mm) | 48 / 0.011 | 49 / 0.010 | 48 / 0.005 | 48 / 0.007 | 49 / 0.003 | 49 / 0.005 | 48 / 0.0004 |
| p95 (mm) | 93 / 0.003 | 93 / 0.011 | 94 / 0.006 | 91 / 0.001 | 92 / 0.008 | 94 / 0.005 | 86 / 0.001 |
| p99 (mm) | 95 / 0.025 | 98 / 0.065 | 96 / 0.028 | 94 / 0.018 | 96 / 0.027 | 97 / 0.051 | 94 / 0.003 |
| max (mm) | 233 / 15 | 1501 / 35 | 1541 / 14 | 183 / 15 | 1531 / 16 | 1482 / 30 | 103 / 12 |
| tyre-frames > 5 mm | 100% / 0.07% | 100% / 0.03% | 100% / 0.03% | 100% / 0.04% | 100% / 0.02% | 100% / 0.02% | 100% / 0.002% |

(7e0b209 had max 31 / 76 / 31 / 31 / 31 / 55 / 21 mm.) Where (share of tyre-frames: before
mean, max / after mean, max mm): banked 6-20%: 52-58, 168-1541 / 0.01-0.08, 12-35; kerbs and
steps under the tread 7-38%: 47-50, 103-1515 / 0.00-0.03, 0-23; twisted ground < 0.5%: 36-84 /
0.00-0.33, 0-9; flat 46-81%: 47, 97-121 / 0.000, 0-14. The remaining maxima (12-35 mm) are steep
edges (ny 0.86, 26-31 cm steps) between the samples. Travel std 16-39 mm, tyres in the air
0.003-0.1% (road twisted beyond 20 cm).

| before / after | MAP1 | MAP2 | MAP3 | MAP4 | MAP5 | MAP6 | crash |
|---|---|---|---|---|---|---|---|
| car into car, drawn (max mm) | 0 / 0 | 0 / 0 | 0 / 0 | 29 / 0 | 38 / 0 | 15 / 0 | 0 / 0 |
| frames car-car > 10 mm | 0 / 0 | 0 / 0 | 0 / 0 | 54 / 0 | 156 / 0 | 44 / 0 | 0 / 0 |
| car into wall, drawn (max mm) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| height shake (/car-min) | 10 / 0.97 | 27 / 1.4 | 10 / 0.96 | 6.5 / 0.42 | 12 / 0.26 | 19 / 1.7 | 2.4 / 0.72 |
| roll shake (/car-min) | 9.3 / 0.09 | 34 / 0.03 | 12 / 0.05 | 3.7 / 0 | 13 / 0.01 | 23 / 0 | 3.8 / 0 |
| pitch shake (/car-min) | 7.0 / 0 | 15 / 0.03 | 5.9 / 0.02 | 4.8 / 0 | 15 / 0 | 14 / 0 | 1.4 / 0 |
| yaw shake (/car-min) | 0.28 / 0.65 | 0.4 / 4.5 | 0.29 / 4.9 | 0.02 / 2.5 | 0.37 / 1.7 | 0.17 / 6.9 | 0.24 / 14 |
| yaw residual p99 (deg) | 0.056 / 0.077 | 0.054 / 0.12 | 0.062 / 0.099 | 0.070 / 0.095 | 0.045 / 0.071 | 0.067 / 0.12 | 0.044 / 0.12 |
| position snaps > 5 cm | 5 / 4 | 70 / 33 | 156 / 117 | 113 / 76 | 136 / 53 | 78 / 122 | 58 / 5 |
| position snaps > 15 cm | 0 / 0 | 0 / 0 | 28 / 0 | 1 / 0 | 18 / 0 | 1 / 2 | 0 / 0 |
| worst snap (m) | 0.06 / 0.07 | 0.13 / 0.15 | 0.17 / 0.14 | 0.16 / 0.11 | 0.70 / 0.13 | 0.17 / 0.16 | 0.08 / 0.06 |
| yaw snaps > 1 deg | 0 / 0 | 0 / 0 | 0 / 20 | 0 / 0 | 20 / 2 | 0 / 13 | 0 / 23 |
| sideways kicks > 30 g | 19 / 8 | 65 / 33 | 114 / 67 | 99 / 57 | 127 / 63 | 87 / 84 | 55 / 10 |
| crabbing > 5 deg (% frames) | 1.4 / 0.52 | 0.78 / 1.0 | 2.6 / 1.2 | 1.7 / 0.40 | 0.81 / 0.22 | 1.2 / 0.84 | 4.6 / 4.3 |

Against 7e0b209: tyres and drawn car-car better everywhere, height / roll / pitch shake the same
(roll and pitch 0-0.09 per car-minute from the lean fade); yaw shake and the 5-13 cm lateral
stairs in traffic (snaps > 5 cm) somewhat up on MAP2-4 and MAP6 (13 -> 33, 106 -> 117, 46 -> 76,
107 -> 122): the quick reactions back into the room change who is where; MAP6's 122 is above
round 1's 78 (a car flickering in and out of the anticipation window; see known issues).

Laps of the followed car (s) and contacts in the whole race:

| map | before | after | car-car impacts / scrapes before -> after | wall impacts / scrapes before -> after |
|---|---|---|---|---|
| MAP1 | 43.07 / 40.12 / 40.13 | 43.07 / 40.12 / 40.13 | 20 / 143 -> 6 / 106 | 0 / 0 -> 0 / 0 |
| MAP2 | 68.22 / 65.47 / 64.33 | 67.95 / 64.35 / 64.62 | 6 / 22 -> 18 / 251 | 0 / 0 -> 0 / 0 |
| MAP3 | 79.65 / 77.65 / 77.20 | 79.65 / 77.17 / 77.43 | 38 / 420 -> 22 / 284 | 0 / 0 -> 0 / 0 |
| MAP4 | 79.08 / 76.02 / 76.23 | 79.48 / 75.85 / 75.88 | 24 / 227 -> 11 / 97 | 0 / 0 -> 0 / 0 |
| MAP5 | 149.83 / 145.98 / 146.37 | 149.95 / 146.20 / 145.95 | 25 / 200 -> 13 / 105 | 0 / 0 -> 0 / 0 |
| MAP6 | 99.92 / 97.07 / 97.07 | 99.62 / 97.20 / 97.08 | 17 / 216 -> 11 / 413 | 0 / 0 -> 0 / 0 |
| crash | - | - | 5 / 3 -> 5 / 14 | 5 / 6 -> 5 / 8 (the scripted wall hit) |

Laps within 0.5 s of round 1 except MAP2 lap 2, 1.1 s faster (traffic). No wall contact in
normal racing on any map, also over longer races (MAP1 300 s, MAP2 420 s, MAP3 450 s, MAP4
450 s, MAP5 700 s, MAP6 500 s: 0 wall impacts, 0 wall scrapes).

CPU (same load, two runs side by side, 130 s): physics 0.185 -> 0.258 ms (MAP1) and 0.141 ->
0.208 ms (MAP3) per 60 Hz frame; the suspension is 0.067-0.079 ms of it (10 cars, 2 steps per
frame), the contact pass unchanged (0.035-0.046 ms). Deterministic: two `--crash-test` runs give
byte-identical traces (SHA-256 B3DAD1FD...).

Plots and sheets (work/agent_physics/r2/sheets): glitches_before_after.png (eight panels, all
maps), map5_tyre_penetration_time.png, contact_sheet_wheels_map5_banked.png (the wrong-way
tilt before, the tyres on the 20 deg bank after), contact_sheet_wheels_map1.png,
sheet_wheels_worst_after.png / sheet_wheels_map6_worst_after.png (the remaining worst cases),
contact_sheet_cars_before.png (drawn outlines over each other at 29-38 mm),
top_map3_wall_before_fix.png (the two MAP3 places of 7e0b209), the frames of the round-1 videos
in work/agent_physics/r2/frames. Traces: b0 (before), a17 (after), a12 (7e0b209).

### Deferred GPU turn (exact commands; done, results in "GPU turn" below)

From the physics worktree (or the integration build after the merge):

```
cd /d <worktrees>/physics
set EXE=build\release\bin\OpenScreamerRTX.exe
set V=docs\videos
set S=work\agent_physics\r2\gpu
mkdir %S%
```

Screenshots (wheel close-ups, low orbit; each also with `--physics-legacy` and `_before`):

```
rem MAP1 bank crease (car 9: tyre articulation 200 mm at 31.4 s and 71.9 s)
%EXE% --track work\MAP1.scrm --follow 9 --time 31.3 --camera orbit --orbit 4.2 0.45 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\wheels_map1_crease_after.png
rem MAP1 kerbs (car 6 at 68.6 s)
%EXE% --track work\MAP1.scrm --follow 6 --time 68.5 --camera orbit --orbit 4.2 0.45 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\wheels_map1_kerb_after.png
rem MAP5 banked curve without bank data (car 9 at 34.9-36.7 s: 1-1.5 m in the road before)
%EXE% --track work\MAP5.scrm --follow 9 --time 36.3 --camera orbit --orbit 4.5 0.5 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\wheels_map5_bank_after.png
rem MAP2 banked curve (car 6 at 26.3 s)
%EXE% --track work\MAP2.scrm --follow 6 --time 26.0 --camera orbit --orbit 4.5 0.5 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\wheels_map2_bank_after.png
```

Crash test before / after (screenshots at the impacts: side swipe 0.11-0.20 s, wall 0.69 /
0.81 s, rear-end 1.03 s, T-bone 1.40 s; each also with `--physics-legacy`):

```
%EXE% --track work\MAP1.scrm --crash-test --follow 0 --time 1.05 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\crash_rear_end_after.png
%EXE% --track work\MAP1.scrm --crash-test --follow 4 --time 1.42 --camera orbit --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\crash_tbone_after.png
%EXE% --track work\MAP1.scrm --crash-test --follow 2 --time 0.85 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\crash_wall_after.png
%EXE% --track work\MAP1.scrm --crash-test --follow 5 --time 0.2 --no-hud --width 1920 --height 1080 --frames 2 --screenshot %S%\crash_side_swipe_after.png
```

15 s videos (`--frames 900 --record <file>.mp4 --width 1920 --height 1080`, STAMP = YYYYMMDD_HHMM
of the recording; check frames at 2 / 7 / 13 s with ffmpeg):

```
%EXE% --track work\MAP1.scrm --follow 9 --time 25 --camera orbit --orbit 4.2 0.45 --frames 900 --record %V%\STAMP_physics_wheels_bank_crease.mp4 --width 1920 --height 1080
%EXE% --track work\MAP5.scrm --follow 9 --time 28 --camera orbit --orbit 4.5 0.5 --frames 900 --record %V%\STAMP_physics_wheels_banked_map5.mp4 --width 1920 --height 1080
%EXE% --track work\MAP5.scrm --follow 9 --time 28 --camera orbit --orbit 4.5 0.5 --frames 900 --record %S%\wheels_banked_map5_before.mp4 --width 1920 --height 1080 --physics-legacy
%EXE% --track work\MAP1.scrm --crash-test --follow 0 --frames 900 --record %V%\STAMP_physics_crash_rear_end.mp4 --width 1920 --height 1080
%EXE% --track work\MAP1.scrm --crash-test --follow 4 --camera orbit --frames 900 --record %V%\STAMP_physics_crash_tbone_orbit.mp4 --width 1920 --height 1080
%EXE% --track work\MAP1.scrm --crash-test --follow 2 --frames 900 --record %V%\STAMP_physics_crash_wall.mp4 --width 1920 --height 1080
%EXE% --track work\MAP1.scrm --crash-test --follow 5 --frames 900 --record %V%\STAMP_physics_crash_side_swipe.mp4 --width 1920 --height 1080
%EXE% --track work\MAP1.scrm --follow 2 --time 6 --frames 900 --record %V%\STAMP_physics_race_pack.mp4 --width 1920 --height 1080
```

Before / after side by side (the MAP5 bank, the same 15 s, centre halves):

```
ffmpeg -y -i %S%\wheels_banked_map5_before.mp4 -i %V%\STAMP_physics_wheels_banked_map5.mp4 -filter_complex "[0:v]crop=960:1080:480:0,drawtext=fontfile='C\:/Windows/Fonts/arial.ttf':text='before (round 1)':x=24:y=24:fontsize=40:fontcolor=white:box=1:boxcolor=black@0.5[a];[1:v]crop=960:1080:480:0,drawtext=fontfile='C\:/Windows/Fonts/arial.ttf':text='after':x=24:y=24:fontsize=40:fontcolor=white:box=1:boxcolor=black@0.5[b];[a][b]hstack=inputs=2" -c:v libx264 -crf 18 -pix_fmt yuv420p %V%\STAMP_physics_before_after_banked.mp4
```

(The same for the crash test: record with and without `--physics-legacy`, stack them.)

### GPU turn (2026-11-29 10:00-10:55)

Shared GPU (two other agents rendering): every engine run waited for the guard
(work/gpu_guard_status.txt) to say OK: 78 runs, 0 HOLD (highest seen at a launch: 71 C, 180 W,
8.1 GB VRAM). Builds with `_CL_=/MP4` at below-normal priority, one engine at a time, vsync on for
the recordings, ffmpeg at 4 threads (`--ffmpeg work/agent_physics/ff4/ffmpeg4.exe`, a wrapper that
adds `-threads 4`: VideoWriter has no thread option). Frame times are not compared (other agents on
the GPU; the recordings are encoder-bound). Everything under work/agent_physics/r2/gpu.

Debug layer (`--debug`, OutputDebugString captured with a DBWIN listener,
work/agent_physics/ff4/dbwin.exe): MAP1 at 30 s (180 + 300 frames, orbit) with the first build and
MAP5 car 9 low orbit (300 frames) with the final build: 0 errors, 0 corruption. Warnings only from
the renderer (66-69 `CreateCommittedResource: Ignoring InitialState UNORDERED_ACCESS` for buffers)
and the live objects at process exit; nothing from this branch's code (no GPU code).

Exports: work/MAPn.scrm (shared) for MAP2, MAP5 and the crash stills; for MAP1 close-ups, the
T-bone video and the race video the fixed exports of work/agent_geometry/exports (read-only; md5 in
its md5.txt): the shared MAP1 export draws car 9's body (model 6) with holes (exporter cache bug,
fixed on feat/glitch-fixes 24fe0ce). The fixed exports have the tyre radius = wheel centre height, so
there the "before" lacks the static 3-9 cm of the shared export; the bank errors show in both.

Screenshots (sbs/NAME.png = before | after at the same moment and camera; *_final = final build):

- MAP5 bank, car 9, 36.3 s: before the chassis leans the wrong way on the 16-20 deg bank, the near
  rear tyre half in the road and the sill in the asphalt; after the car sits on the bank, all four
  tyres on top of the road.
- MAP2 bank, car 6, 26 s: before the rear tyres are cut by the road (shared export: static offset
  plus the bank); after the tyre bottoms are on the road.
- MAP1 bank crease, car 9, 31.3 s: before the nose is in the grass at the crease; after the car is
  on the road, rolled with the crease. From the 0.45 m orbit it can look lifted (grass in front,
  shadow on the far side); tools/physics/section.py on a trace of the same moment puts all four
  tyres at 0 mm on the road faces (tr/sec_map1_c9_313.png).
- MAP1 kerb, car 6, 68.5 s: the car on a ~20 deg banked kerb, tyres at 0 mm in the sections
  (tr/sec_map1_c6_685.png); the 4.2 m orbit is too close for this car (the camera under its tail);
  the 7 m orbit (wheels_map1_kerb_wide_final) shows it on the bank.
- Crash test at the impacts (rear-end 1.05 s, T-bone 1.42-1.45 s, wall 0.85 s, side swipe 0.2 s):
  the contact response is round 1's (unchanged by design); no body inside another or inside the
  wall in either version; after, the tyres stay on the road through the impacts (trace: travel 0,
  on the ground). Recovery: the T-bone cars turn back to their lines at up to 120 deg/s from 4 s
  (the yaw spring), smoothly.

Found on screen and fixed:

1. Orbit camera under the road (camera only). A low orbit (0.45-0.5 m) on a bank or a downhill
   stretch had the eye below the road on the uphill side: the road was culled from below and the
   car seemed to float or rear up (MAP5 car 9 at 39-40 s, the 28 s recording; the trace has all
   four tyres on the ground, travel -8..+7 cm). The eye is now kept 0.3 m over the road under it
   (the face nearest to the car's road plane carried out to the eye; the plane if none), so a
   ceiling or bridge is not taken for the ground.
2. Crash-test takeover. At `scriptUntil` (4 s) the drivers of the two T-bone cars got the full
   lateral law at once: the offset the traffic around the wreck asked for became a 9-10 m/s sideways
   step in one frame (~60 g) and, through the heading that follows the lateral speed, a +13 deg
   heading flick and back within 0.2 s (car 4; car 3 +14 deg). Round 1 had an 8 cm 60 Hz flicker
   there instead. The driver now eases in over 1 s (the approach gain ramps 0 -> 1 after
   `scriptUntil`; cars with `scriptUntil` 0, i.e. every normal race, are not affected). Crash trace
   (round 2b -> now): yaw snaps > 1 deg 23 -> 4, sideways kicks > 30 g 10 -> 8, car-car / wall
   impacts 5 / 5 unchanged, scrapes 14 / 8 -> 15 / 8; yaw zigzag 13.9 -> 16.3 per car-minute and
   position steps > 2 cm 56 -> 69 (the lateral stairs below last longer while the two cars settle).
   A 0.5 s ramp was tried and dropped (yaw snaps 45, steps > 5 cm 40).

Headless re-check with the final build (`--sim-only`, 3 laps, all maps): the MAP1-6 traces are
byte-identical to round 2b (a17): same laps (MAP1 43.07 / 40.12 / 40.13 s, MAP2 67.95 / 64.35 /
64.62, MAP3 79.65 / 77.17 / 77.43, MAP4 79.48 / 75.85 / 75.88, MAP5 149.95 / 146.20 / 145.95, MAP6
99.62 / 97.20 / 97.08), 0 wall impacts and 0 wall scrapes on every map; `--physics-legacy` crash
test byte-identical to round 1 (b0). Traces in hlf/.

Videos (15 s, 60 fps; frames at 2 / 7 / 13 s checked, final/*.png), in
docs\videos:

- 20261129_1041_physics_wheels_banked_before_after.mp4 (2560x720): MAP5 car 9 from 28 s, orbit
  4.5 / 0.5, shared export, round 1 | round 2b. At 5-9 s the round-1 car leans the wrong way with
  its rear tyre half in the road; the round-2 car sits on the bank.
- 20261129_1052_physics_crash_tbone_before_after.mp4 (2560x720): MAP1 (fixed export) crash test,
  orbit around car 4 (the parked car hit at 40 m/s), round 1 | final build. Same impact and slide;
  at 4 s the takeover is smooth (no heading flick).
- 20261129_1041_physics_race_pack.mp4 (1920x1080, HUD): MAP1 (fixed export) race from 6 s, chase car
  2: car 3 rubbing alongside, the tunnel, overtakes; no overlaps, jumps or snaps seen.

Raw recordings in vid/: bank_map5_before/after, crash_rear_before/after (chase, car 0 into car 1 and
the barrier: same in both), crash_tbone_before/after/after2, tbone_low_before/after (orbit 6.5 / 1.0
around car 4, shared export: the camera goes through the overpass pillar and a passing car at 5-7 s,
not used), race_pack; paired contact sheets *_pair_sheet.png.

Known issues (GPU turn):

- Lateral stairs in close traffic: 3-4 cm moves alternating with holds (30 Hz), with a 0.3-1 deg
  yaw ripple (the heading follows the stepped lateral speed): e.g. the T-bone cars at 4.3-5.5 s.
  Known since round 2 (smoothing the lateral law doubled the car-car contacts); barely visible at
  60 fps, not addressed.
- The orbit camera has no collision: low or close orbits pass through walls, pillars and other cars
  (diagnostic camera).
- The fixed MAP1 export shows a lighter green quad in the grass by the bank crease (ground fill?
  exporter, not physics).

### Merge notes (round 2)

Own files added: src/ScreamerSuspension.cpp, src/PhysicsTrace.cpp, tools/physics/*. Own files
changed: src/ScreamerCollision.cpp, src/CollisionWorld.* (OutlineWallDepth, GatherSurface,
SurfaceHeightIn, SurfaceTopIn). Shared files: src/ScreamerScene.h (one block after `physicsFrames_`, public
`OpenTrace`, `physicsLegacy_`, `TyreContactHeight`, `orbitRadius_ / orbitHeight_` after
`Contacts()`, `Manners::roomLo / roomHi`, `SettleContact` no longer static), src/ScreamerScene.cpp
(Step: `DriverManners(..., dt)`, `SteerToLateral`; Update: lean `c.roll * LeanScale(k)`,
`c.pitch * LeanScale(k)`, body `face * lean * SuspendedBody(k) * chassis`, wheels
`XMMatrixTranslation(w.offset.x, WheelHeight(k, wheel),
w.offset.z)`, orbit radius / height, `TraceFrame()` at the end), src/main.cpp (`--physics-trace`,
`--physics-legacy` set before Load, `--orbit`), README.md. src/Contacts.h unchanged (md5
53b540d81574428514c32454ab1057ab).

`git merge-tree` of the round-2 code (7e0b209 and the round-2b fix) against the branches: main and feat/glitch-fixes clean;
integration (3f16487, again at 63c74d0 for d09fff1) conflicts in ScreamerCollision.cpp, ScreamerScene.cpp, main.cpp,
README.md; feat/multiplayer and feat/effects in ScreamerScene.h/.cpp and main.cpp; feat/damage,
feat/content-pipeline, feat/coast-to-coast in main.cpp (and README for content-pipeline).
multiplayer, effects, damage and content-pipeline are already in integration, so the merge
that matters is into integration; the resolutions:

- ScreamerCollision.cpp, BuildCollision: integration moved the wall-room loop into the member
  `MeasureRoom(Path&, float tight)` (course lines use it); round 2 moved the collision world and
  the room into the static `BuildTrackCollision(vertices, indices, track, atlas, atlasW, atlasH,
  carHalfWidth, lineHeights, cleanLines, paths, world)`. Keep `BuildTrackCollision` and make
  `MeasureRoom` static with the world and the band height as parameters (`MeasureRoom(const
  CollisionWorld& world, Path& p, float height, float tight)`, its body unchanged but
  `world.SideRoom` and `slab.height = height`); in `BuildTrackCollision` the loop becomes
  `tight += MeasureRoom(world, p, height, carHalfWidth + kWallMargin); samples +=
  p.roomLeft.size();` with `height` = `lineHeights[line]` (the roof of the car that races the
  line + 5 cm, at least 1.4 m: the 1.4 m band of round 1 let a 1.63 m roof hit a post on MAP3).
  The course code calls it with `world_` and the heights of its lines' cars or, for a leg loaded
  on a loader thread, builds that leg with `BuildTrackCollision(..., lineHeights, true, legPaths,
  legWorld)` (one CollisionWorld per thread: its queries use per-world scratch).
- ScreamerScene.cpp, Update: the lean line merges (nobody else changed it). The body line
  conflicts with effects' thruster block: keep the block, write its first line as `XMStoreFloat4x4(&draws_[d++].world, face * lean *
  SuspendedBody(k) * chassis);` (the thruster's `th.world` then carries the suspension). The
  wheel line merges cleanly. In effects' tyre contact replace the `0.0f` height of
  `tc.position` with `TyreContactHeight(k, size_t(&w - m.wheels.data()))` (the bottom of the
  tyre: 0 on a flat road, up on a kerb), so smoke and skid marks stay under the tyre;
  `tc.radius = w.radius` is the exported field (centre height), fine for sizes.
- main.cpp: keep both usage blocks; put `s->physicsLegacy_ = opt.physicsLegacy;` before
  `if (!opt.track.empty() && !s->Load(opt.track))` (Load cleans the racing lines; LoadPacks'
  BuildCollision uses the same flag); keep `hideThrusterLamps_` and add the trace / orbit lines
  after it. The shared `--sim-only` block is not touched: `--physics-trace` writes from
  Update() in any mode (headless, race, rendered).
- README: keep integration's text; append the two suspension sentences after "(a player's car
  takes the response on its own driving model)."; add `[--orbit R H]` to the option line and
  the `--physics-trace` line under `--sim-only`.

What changed for the other systems:

- Car pose: `c.pos / fwd / right / up` (chassis frame, footprints, contacts, network `rot`)
  keep their meaning; on banked curves without bank data they now tilt with the road (round 1
  could tilt them the wrong way). The drawn body (`draws_[carDrawStart_[k]]`) is the chassis
  plus the suspension (heave up to ~10 cm over its rest, pitch / roll of a few degrees) and the
  lean; at rest it sits higher than in round 1 by the tyre's radius minus its centre height (2-9
  cm with the current export, 0 with feat/glitch-fixes' re-export).
- Wheels: draw = spin * steer * T(offset.x, WheelHeight(car, wheel), offset.z) * face * chassis
  (each tyre and its hub at their corner's height). Damage's `WheelTilt` composition
  (spin * tilt * spin^-1 * wheel) still holds; detached hubs simply are not drawn.
- Effects: tyre contact height from `TyreContactHeight` (above); smoke emitters unchanged.
- Damage: poses from the drawn body matrix, so dents land where the body is drawn; contact
  events unchanged.
- Multiplayer (external cars): PlaceCar is still skipped for them; `UpdateSuspension` runs for
  every car from `c.pos / fwd / right / up` as their driver sets them, so their tyres find the
  road and the body tilts with the road under the wheels even with the flat axes Race.cpp
  sets. The airborne yaw kick found on integration is in `ArcadeDrivingModel` (PlayerCar.cpp,
  not on this branch): damp `yawRate_` while airborne (e.g. `yawRate_ *= exp(-1.5f * dt)`) and
  brake it hard beyond ~70 deg, as `SettleContact` now does for AI cars without a driver.
- Content packs: a corner without a kind-2 tyre uses its whole wheel (radius from its mesh).
- feat/glitch-fixes: merge-tree clean. Its re-exported tyres remove the static offset; its
  ground fill faces are surfaces too (the face nearest to the chassis plane is still the road).

GPU turn, for `integration` (which already has round 2b): two small hunks, both apply as they are
(integration's orbit block and `SteerToLateral` are identical to this branch's before the change):

- src/ScreamerScene.cpp, Update, `CameraMode::Orbit`: after `XMStoreFloat3(&camera_.eye, carPos +
  offset);` the 8 lines that keep the eye 0.3 m over the road (`cars_[follow].pos / up`,
  `world_.SurfaceHeight`). Camera only; no effect on the simulation, traces or netplay.
- src/ScreamerCollision.cpp, `SteerToLateral`: the `approach` gain with the 1 s ease-in after
  `scriptUntil` (crash test only: `scriptUntil` is 0 for every car outside the crash test, so
  nothing else changes). Normal races are byte-identical.
- `git merge-tree` of feat/physics (fc8b682 + plan) against integration 2ecd3f2: clean.

### Known issues / left (round 2)

- Wall contacts in normal racing: 0 on all maps after round 2b (also over 5-7 laps). The
  races are chaotic: any change to the AI moves who is where; the room tables (2 m slabs, per
  line up to its car's roof) are what keeps cars off the walls, a car racing another car's line
  (crash test, a player) uses that line's height.
- Yaw shake counts went up (the heading now turns with moves across the road); p99 0.07-0.12
  deg. The racing manners still flicker for a car at the edge of the anticipation window: the
  hold turns that into 5-13 cm lateral stairs in traffic (MAP6: 122 frames over 5 cm in a race,
  round 1 78); smoothing the lateral speed removed them but doubled the car-car contacts.
- Remaining tyre maxima 12-35 mm: steep edges (26-31 cm, ny 0.86) between the tread samples
  (0.002-0.07% of the tyre-frames over 5 mm). MAP2 has a 370 m^2 flat face 0.3 m over the road
  where the road dips under it (left out of the tyres' top layer; exporter question).
- Crash-test cars before their driver takes over still slide sideways freely (by design).

## Merge notes (round 1)

- Shared files touched: src/ScreamerScene.h (CarModel footprint, CarState contact fields,
  Path room tables, private methods and members, `Contacts()`, `crashTest_`, `logContacts_`),
  src/ScreamerScene.cpp (Load: `BuildCollision()`; ResetSimulation: `ResetCollisions()`;
  Step: line frames by `c.path`, `RacingManners`, `driven`, rebound, `SettleContact`, steer
  with `yawOfs`; Update: `Advance(dt)`, chassis from `c.pos/fwd/right/up`, path index in
  telemetry and camera, `LogLapContacts()`), src/main.cpp (`--crash-test`, `--sim-only`,
  `logContacts_`), README.md (one paragraph, two command lines, layout entries).
- Own files: src/CollisionWorld.*, src/CarCollision.*, src/ScreamerCollision.cpp,
  src/Contacts.h (byte-identical contract, md5 53b540d81574428514c32454ab1057ab).
- API: `const std::vector<ContactEvent>& ScreamerScene::Contacts() const` - contacts of the
  last Update(), all its simulation steps; per step one event per car per contact (a car-car
  contact gives one event for each car, normal towards that car; wall contacts merged per
  normal cluster), position on the car, horizontal unit normal, relSpeed = closing speed
  before the response, impulse = speed change of car A along the normal (summed over the
  substeps), type 0 car-car impact / 1 wall impact / 2 scraping (closing < 2 m/s).
- Multiplayer (external cars): the solver works on any `CarBody`. At merge: keep
  `c.pos/fwd/right/up` of an external car set by its driver (from `rot`); skip `PlaceCar` for
  it in `Advance` and `ApplyContactResponse` must hand `push / dVel / dYawRate` to its
  driver (e.g. `ApplyContact`) instead of the racing-line mapping; RaceSession::Contacts()
  (two-circle player-vs-AI contact) is then replaced by this pass.

## Known issues / left (round 1)

- Material passability is a heuristic from the racing lines (25% share); a real wall made of
  a material the lines cross that often would become passable (none found on MAP1-6).
- The AI keeps within 3 m of its line for traffic: lines that converge in a corner still
  produce some low-speed contacts in the lap-1 pack.
- Crashed cars recover by the racing-line model (yaw spring, slide decay): no spin-outs
  beyond 90 deg, no reversing.
- Car models are ~1.5x real size; footprints, masses and the rules above use them as they
  are.

## Progress log

- 2026-11-29 00:33: plan created. Mesh probe (MAP1): roads 20-30 m wide bounded by vertical
  textured walls (pattern 5), tunnel with a ceiling at 4 m, banked section made of a tilted
  plane (ny 0.94) with 3 cm seam skirts (must not count as walls). Paths start on a 2 x 5
  grid (15 m x 15 m spacing). Path 0 runs 3.9 m from the left wall at the start.
- 2026-11-29 00:45-00:55: CollisionWorld, CarCollision, ScreamerScene hooks, --crash-test;
  first MAP1 run: lap 1 43.07 s, 35 car-car impacts, 1 car-wall impact, physics 0.256 ms/frame.
  Session interrupted (crash) at 00:55.
- 2026-11-29 01:05: resumed. ScreamerScene.h/.cpp were found zero-filled (interrupted write);
  rebuilt by replaying the recorded patches of the previous session on HEAD (the last edit
  after 00:54:56 was lost with the end of the transcript). Builds and runs. Commit 60abea4.
- 01:15: `--sim-only` (headless) and a baseline build of b7f336a for exact comparisons.
  Collision code moved to src/ScreamerCollision.cpp. Car 9's 41 m/s wall hit on the banked
  section = seam skirts on the crease: faces now measured by their height at one point.
- 01:20: anticipating racing manners (car-car impacts 79 -> ~20 over 3 MAP1 laps); glancing
  rule for end faces flush with a wall (a 210 km/h dead stop of car 7); rebound; grid check;
  impact threshold 2 m/s; crash test spread along the straight; videos verified. Commit 011f34b.
- 01:35: other maps. MAP4: footprints 12 x 19 m (headlight beams in the bodies) -> bounded by
  the wheels; light shafts on the lines -> faces/materials crossed by the racing lines are
  not solid. MAP3: posts at the road edge missed by the ray room -> slab room. MAP2: banked
  curve without bank data -> room from the road profile; layered road skirts. Commit 729ba25.
- 01:50: shared-file hooks reduced (SettleContact, ApplyContactResponse, LogLapContacts in
  ScreamerCollision.cpp), README, plan, final verification.
- 2026-11-29 06:37 (round 2, CPU only): round-1 videos reviewed on ffmpeg frames (orbit views:
  tyres flattened by the road). `--physics-trace` + tools; baseline traces of all maps and the
  crash test: tyres 48 mm into the road on average, 1-1.5 m on banked curves without bank data
  (wrong-way tilt), shake, lateral 60 Hz flicker, MAP5 line folds.
- 07:10: suspension, road search around the car's own plane, line folds, `--physics-legacy`
  (reproduces round 1 exactly). Second-order and acceleration-limited lateral laws tried and
  dropped (2x the car-car contacts, cars into walls); the round-1 first-order law kept with the
  heading following it, dead-ahead side choice, crowded hold, follow-speed release.
- 07:40: coordinator: undamped yaw kicks while airborne on integration -> SettleContact damps the
  spin of cars without a driver; `BuildTrackCollision` callable per course leg. Final runs a12,
  determinism (byte-identical traces), CPU, plots and sheets, GPU commands, merge notes.
- 08:30 (round 2b, coordinator: MAP3 wall regression): debug build with the manners of the last
  second before each wall contact; causes: the room band (1.4 m) under a 1.63 m roof (post 1.3 m
  off the line) and a slow return into a narrowing room. Fixes: room per line up to its car's
  roof, quick reactions outside the room; tried and dropped: the tallest roof for all lines,
  widened footprints, a smoothed lateral speed. Tyres: 21 samples, top layer (not terrain
  planes); lean fade near other cars. 0 wall contacts on all maps (also 5-7 laps), laps within
  0.5 s (MAP2 lap 2: 1.1 s faster), deterministic.
- 10:00-10:55 (GPU turn, shared GPU, guard OK on all 78 runs): release build, debug layer clean;
  before / after screenshots of the four wheel moments and the crash impacts (MAP5 bank: wrong-way
  lean and tyres in the road before, on the road after). Fixed: the low orbit camera under the road
  on banks and slopes (cars looked afloat), the crash-test takeover step (9-10 m/s sideways in one
  frame, 13 deg heading flick). Normal races byte-identical to round 2b; videos
  20261129_1041_physics_wheels_banked_before_after, 20261129_1052_physics_crash_tbone_before_after,
  20261129_1041_physics_race_pack.
