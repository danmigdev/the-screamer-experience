# S1 original driving model from STARTH.EXE

Created: 2026-12-02 20:40:05. Owner request after rejecting the handbrake drift candidate: "la sensazione deve essere esattamente come in screamer originale. riesci a ricavarla dal gioco originale?" ("the feel must be exactly like the original Screamer; can you derive it from the original game?"). Owner: "ok" to start.

Constraints: [consolidation roadmap](20261202_194351_agent_consolidation_roadmap.md). The original executable is only disassembled statically, never run. No downloads. CPU BelowNormal with affinity 0xF0; no GPU for analysis. Raw disassembly and derived numbers stay under sc/work (not committed); this plan records findings and addresses. DOSBox validation needs a separate owner approval to download, to be asked when validation is reached.

## Known facts

- Screamer 1 controls (original SETUP.EXE strings): Accelerate, Brake, Steer Left, Steer Right, Gear Up, Gear Down. There is no handbrake; slides come from the car model.
- CARS_DATA per car: maxspd (units/s, 256 units per metre), maxrpm, grip, accel, shiftmode, n_shifts, six gear ratios (see 20261129_203303_physics_data.md). The earlier notes give slide/spin thresholds of grip*16000 / grip*26000; the code location is still to be confirmed.
- Ground rule: STARTH.EXE 0x011E0B reads byte 0x6B of the road block hit; 0x011B50 compares it with 'e' (rough grass).
- Analysis tools: tools/le.py (LE/DOS4GW loader with fixups), tools/disasm.py (Capstone; --func, --callers), the numerical venv sc/work/agent_rally/venv.

## Steps

- [x] 1. Static analysis: locate the player car update and recover the model as a spec with addresses, constants and pseudo-code (sc/work/agent_s1_physics/20261202_204005/).
- [ ] 2. Reimplement it as a separate S1 driving model in the engine, behind its own selection; the current model stays unchanged until accepted.
- [ ] 3. Same validation as the drift candidate: 277 regressions, headless A/B, two guarded 15-second videos, then the owner drives it.
- [ ] 4. Optional, only after owner approval of the download: compare against the original running in DOSBox with identical inputs.

## Log

### 2026-12-02 20:45: DOSBox for validation (owner approved the download)

The owner said DOSBox should come with the original game. Only sc/game/dosbox.conf exists (svga_s3, 16 MB, 1280x960 window, cycles=max); no DOSBox executable was found on the PC. The owner then approved downloading it ("ok scaricala tu").

- Official DOSBox 0.74-3 Windows installer from SourceForge: sc/work/tools_local/dosbox-0.74-3/download/DOSBox0.74-3-win32-installer.exe. SHA256 a9e270217d12867c2609d9423d1b2ed83fcf7cd08aeeee3ab09a4afdf9e9418e; MD5 10f38d3d4b19c58c04d465bd1acd24f0 matches the MD5 SourceForge publishes for the 0.74-3 release. Not Authenticode-signed (normal for DOSBox).
- Unpacked with the local 7-Zip into sc/work/tools_local/dosbox-0.74-3/app (DOSBox.exe, SDL.dll, SDL_net.dll, docs). The installer was NOT run: no registry or Start-menu changes. Nothing has been launched yet.
- It is a local tool only, not part of the product or any release (DISTRIBUTION_POLICY).

### 2026-12-02: owner rule on reverse-engineered code (project-wide)

Owner: "importante project wide, il codice prodotto da reverse engineering non deve essere riusato, va adattato per non infrangere copyright" ("important, project-wide: code produced by reverse engineering must not be reused; it must be adapted so as not to infringe copyright"). Codified in docs/DISTRIBUTION_POLICY.md ("Reverse-engineered behaviour"). The running analysis agent was told to deliver a behavioural spec (rules and equations with evidence addresses), not transliterated routines, and to list embedded constants separately from data read from the user's files. Step 2 writes the model independently from that spec.

### 2026-12-02 21:25: step 1 done: behavioural spec of the original player model

The spec (behavioural, per the rule above) is in sc/work/agent_s1_physics/20261202_204005/spec.md. Local evidence (marked NOT FOR REUSE) is in evidence/; analysis scripts are in scripts/. Static analysis only; nothing executed.

Key findings:
- No tyre model. Steering is exact bicycle geometry about the rear axle (no understeer). Lock eases from 18 degrees at rest to 1 degree at top speed. Keyboard steering eases with a time constant of about 0.19 s; a joystick sets the angle directly.
- One physics step per frame (max 50 fps). Decays are defined per 1/50 s. Original bug: an off-by-one table read at exactly 50 fps; the remaster caps the row.
- Speed is the state; rpm is derived from it. Embedded gear factor table; automatic shifts at 8500/4000 rpm; brakes 0.3*maxspd per second; no reverse.
- Slides happen only on track stretches with a slide factor k > 0, which comes from the track marker files MAPn.MRK (most stretches k = 0). Lateral load = k*1e-4*v^2*yaw rate, plus grass terms. Above grip*16000: throttle cut, outward drift, drawn body yaw up to 88 degrees, slower steering. Brake lock above grip*11500 (brake*speed). A cosmetic 360-degree spin of about 3.6 s triggers above grip*26000 ((brake + 0.5) * load).
- Grass jitters and jolts the car and adds load; no speed loss. Walls multiply speed by (1 - 0.9*|sin impact|) and apply a knockback and a yaw kick.
- Verified by me: the float constants 16000, 26000 and 11500 are adjacent at 0x1005CC/0x1005D0/0x1005D4.
- Open: the outward drift and the slide spin appear only in LEFT turns (sign tests near 0x0180A5 / 0x017F16; the same in STARTL.EXE). Likely an original bug. Check in DOSBox before deciding whether to reproduce it. Also unknown: the slide factor before the first marker, the wall-line format, joystick calibration.

Implication for step 2: the remaster needs the per-stretch slide factor from the user's MAPn.MRK files, read through the local generation path rather than embedded.

### 2026-12-02 21:50: left/right asymmetry resolved; owner decision: symmetric

Owner decision: "il comportamento deve essere uguale sia a sinistra che a destra" ("the behaviour must be the same left and right"). Backlog card S1-065 created (board revision 53). Work starts after the DOSBox check.

Owner hypothesis checked ("on a banked curve the drift can only happen in the curve's direction, for physical reasons"). Static analysis says no:
- Both tests are signed and depend only on sign(steering angle) * sign(k). The outward slide speed is discarded below +10.0 (data 0x10080C = 10.0, test at 0x0180AB). The spin test at 0x017F16 compares the signed (brake+0.5)*load with grip*26000.
- The grip test just before uses the magnitude (fabs at 0x017EED; verified by me). Banking enters only as |cos roll|, which has no direction. No marker or road-block field encodes curve direction for the slide.
- The designers enabled slides on bends of both directions (49 '+' vs 48 '-' across the 12 MRK files). MAP1 gets 4/0 and the reversed MAP1I gets 0/4, which matches the owner's clue. Conclusion: a missing absolute value, i.e. an original bug. In '-' bends players still saw the body yaw, the throttle cut and slower steering, but no outward push and no slide spin.
- Remaster: compare by magnitude (symmetric). The original quirk may only ever be an optional mode, if the owner asks.
- Evidence: sc/work/agent_s1_physics/20261202_204005/spec.md section 10, evidence/turn_directions.txt.

DOSBox 0.74-3 started with the original from an isolated copy (sc/work/dosbox_s1: game copy, CD image mounted read-only, captures/ for Ctrl+Alt+F5 recordings). The owner tries MAP1 (outward slide applies) and MAP1I (it does not) by hand.

### 2026-12-02 21:15: DOSBox reference recording of the original (owner-driven)

The owner drove a 3-lap MAP1 race in the original under DOSBox and recorded it: sc/work/dosbox_s1/capture/starth_000.avi (ZMBV 640x480, about 70 fps, 92.7 s, SHA256 b994fac23f91dbac30b8fb745debae2432c68796bad8822d4e31d6ff1d4680cb; local, original-derived, not committed). Contact sheet: sc/work/dosbox_s1/frames/contact.png. Visible: Shadow with an automatic box; body yaw into the left-hander at about 330 km/h; a slide in the tunnel left-hander at about 249 km/h with the body clearly sideways and tyre smoke while the car keeps its course. This matches the spec (body yaw, throttle cut, steering-led trajectory). The reversed tracks (MAP1I) cannot be selected before finishing the game; not needed, since the static evidence is conclusive and the owner chose symmetric behaviour.

DOSBox check done. S1-065 starts.

## S1-065 design (2026-12-02 22:00)

Clean-room process: the implementer works ONLY from spec.md (the behavioural description). It does not read evidence/, scripts/ or any disassembly, and does not disassemble anything. The code is written in this project's own structure: SI units, the engine's axis and sign conventions, continuous-time easing.

Coordinate check (done): original units / 256 = engine metres on the same x/z axes. Every MAP1 marker lies within 0.4-10 m of the engine's racing line. Marker 1 (k = 0.98) sits at the corner 1 entry (race time 5.9 s on the autopilot run), and marker 2 (k = 0) at its exit.

Components:
1. Data tool `tools/s1_drive_data.py` (new; independently written readers for documented data formats). It reads, from the user's extracted originals, the per-car records (GEN CARS_DATA, through the existing physics_decode parsers) and the track's MRK slide zones (count + 32-byte records: radius, zone kind, AI value, slide factor, flags, x, y, z). It writes a local sidecar `<TRACK>_s1drive.json` next to the export: car records plus zones in metres. Nothing original is embedded in source; tests use synthetic fixtures.
2. Engine model `ClassicDrivingModel : IDrivingModel` (new files): planar dynamics core (testable without a track) plus road contact (height, tilt, edges) through RoadModel. It reproduces the spec's behaviour symmetrically (magnitude tests), with decays converted to frame-rate-independent continuous easing equivalent to the per-1/50 s bases.
3. Selection: a new race option `--driving classic` with `--driving-data FILE` (default: the sidecar next to the track). The default stays the current arcade model, so nothing changes unless selected.
4. Scope of the first candidate: steering and lock, engine/gearbox/top speed, brakes and brake-lock yaw, slide zones (throttle cut, outward slide, body yaw), the cosmetic spin, wall response at road edges (speed loss by obliqueness, knockback, yaw kick). Deferred, and listed honestly: launch wheelspin, grass jitter/jolts (needs the rough-ground surface flag), the tumble crash, prop contacts, manual gearbox keys.
5. Validation: native unit test of the core (mirror symmetry; k = 0 never slides; 0-100 km/h about 5.3 s and top speed about 324 km/h on the speedometer scale for the Shadow; slide onset near the spec example speeds), 277+ regressions, headless A/B on MAP1, guarded videos, comparison with the owner's DOSBox recording, then the owner drives.

### 2026-12-02 21:50: S1-065 candidate c1 (clean room) built and verified

The implementer read only spec.md, never the evidence or scripts. Changes are uncommitted in wt/consolidation-stage (base 55da983): src/ClassicDriving.h/.cpp (new), src/Race.h/.cpp (`--driving classic|arcade`, default arcade; `--driving-data FILE`; no fallback), tools/s1_drive_data.py + tests, tools/test_classic_driving.cpp/.bat, and its own plan 20261202_213634_s1_classic_driving_model.md. Patch: sc/work/agent_s1_classic/20261202_2200/candidate.patch (SHA256 d3b961c7...). Runtime build/classic_c1/bin/tse.exe SHA256 42713979414be1a455c843e7651f17989e005ff535ae2e4fd847e76b2cb16699.

Verified by me: build exit 0; 282 Python tests (277 + 5) and 53/53 native core checks pass; the arcade default trace equals the baseline (2701 rows, 0.0 m). Clean-room scan: no original routine addresses or original car/track values in engine code. Only the spec's behavioural constants appear, as named constants. The test car uses the spec's example values.

Behaviour notes:
- Symmetric by design; mirror test exact.
- 0-100/200/300 km/h in 4.77/10.48/14.77 s (spec 5.3/11.0/15.3; the gap comes from the deferred launch wheelspin). Top speed 323.7 km/h.
- Autopilot lap 41.48 s with no slides (it plans well under the load limit).
- In MAP1 corner 1 (k 0.98), following the line at full throttle stays at about 40% of the slide limit. A full-lock key tap at about 219 km/h slides: throttle cut, outward 12.9 m/s, body 0.13 rad. Expected for the original's keyboard style (full-lock taps).
- Deferred: launch wheelspin, grass, tumble, the original's car/prop contacts, manual gearbox keys, joystick without easing.

Videos (guarded, local):
- 20261202_214347_s1_classic_c1.mp4 used the WRONG script (an earlier iteration that hits walls at 8.9/9.9 s and does not slide). It is kept as an honest record, not as acceptance.
- 20261202_214541_s1_classic_c1_tap.mp4 is the correct tap script: slide 11.53-11.93 s at 221 -> 214 km/h, body 0.13 rad, smoke and marks visible at 12 s; the open-loop script then hits the outside wall at 12.44 s. Content hashes unchanged; peak 2.76 GiB VRAM / 54 C / 69 W.

Next: the owner drives the candidate and compares it with the DOSBox original. Not promoted.

## S1-066: full feel reverse engineering (2026-12-02 22:10)

Owner, after driving c1: "cosi non ne usciamo, l'engine deve essere reversato" ("this way we won't get anywhere; the engine has to be reverse engineered"). Then: "per me sarebbe meglio fare il reverse e riprodurre le logiche senza copiare ... io non voglio fare da tramite per darti le risposte" ("I'd rather do the reverse engineering and reproduce the logic without copying ... I don't want to be the go-between who relays the answers to you"). Proposal accepted ("ok fanne una card" - "ok, make a card for it"): card S1-066 (P0, in progress, board revision 56).

- No owner-in-the-loop comparisons. DOSBox stays available, but the plan does not depend on it.
- Static RE of everything the player perceives, as behavioural specs plus measurable verification facts. These facts become automated acceptance tests.
- Clean-room implementation by a separate agent; the owner drives only the final candidate.
- Order: controls/steering (c1 defect: Input.cpp's keyboard ramp of 3.5/s stacks on the model's own easing, so steering is about twice as slow and quick taps never reach full lock), then the chase camera, then the remaining physics (launch, grass, tumble, contacts) and 50 fps timing.

### 2026-12-02 22:30: S1-066 candidate c2 (clean room): original controls and launch

Uncommitted in wt/consolidation-stage on top of c1. Evidence: sc/work/agent_s1_classic/20261202_2215_c2 (candidate.patch, c2/, smoke_c2/). Runtime build/classic_c2/bin/tse.exe SHA256 364b9c5a8c303616ba9179e254845d5dd705537e8cd34f29551478f0b58ddffe.

Verified by me: build exit 0; 282 Python tests with no failures/errors/skips; 87/87 native core checks; sources unchanged since the build; arcade default trace identical to the baseline (2701 rows, 0.0 m, same header; lap 40.44 s).

- Classic mode now uses the raw controls: a steering key requests full lock immediately and only the model eases (63% of the lock in 0.20 s, against 0.35 s in c1; a 0.1 s tap reaches 41% of the lock, against 10%). Throttle is instant; the brake key ramps with the original's base; a stick sets the angle directly with the original's dead zone. The arcade input path is unchanged.
- Launch wheelspin implemented: 100/200/300 km/h in 5.18/10.88/15.18 s (spec 5.3/11.0/15.3), top speed 323.7 km/h. Classic autopilot lap 41.84 s.
- Open points:
  - Automatic first gear engages only above 8500 rpm, so an analog pad trigger below about 0.94 never pulls away. Proposal: in classic mode treat Accelerate as on/off (the original's control is a digital key) - to apply in c3.
  - A brake lock while going straight yaws left (the spec's rule for "straight"); review for symmetry.
  - The slide flag toggles at the exact grip limit (power cut, then below the limit again) - check whether that is visible.

### 2026-12-02 22:45: S1-066 feel analysis delivered; candidate c3 started

Static analysis delivered in sc/work/agent_s1_physics/20261202_2215 (spec_feel.md; facts.json/facts.md with 53 measurable facts; evidence/ and scripts/ marked not for reuse). Key behaviour:
- Default view is the near chase. The camera orbits the car at 1300 units on a view axis tilted 10.8 degrees down, looking at a point 300 units above the car. Its yaw follows the TRAVEL heading with a 0.20 s time constant, and it ignores the drawn body angle, so slides are seen as the body turning. There is no position lag and no wall collision. Horizontal FOV 102.7 degrees (640x400, focal 256 px). The far chase uses 1700 units and 7.2 degrees.
- HUD speed digits = 0.017 x internal speed, so the Shadow's top speed reads 340 (c1/c2 showed 324 on the old 340/21000 scale).
- Keys are full scale at once, with no repeat delay.
- Gaps filled: launch visuals; the tumble (4 air phases, 1.62 s); car-car contact (two circles per car, knockback 0.21 v, speed x0.95 per contact frame); the slide factor is picked up from marker 0 in the first frames; off-road means outside the road-block polygons.
- Notable: hard straight-line braking from 300 yaws about 57 degrees to a fixed side (left). The remaster follows owner symmetry instead: it yaws toward the most recent turn side, and does not yaw without turn history.
- Recommendation adopted: a fixed 50 Hz model step with interpolated rendering.

Candidate c3 (clean room, from spec.md + spec_feel.md + facts only): fixed 50 Hz classic step, the original chase cameras, the classic HUD readout and rpm/gear, Accelerate as on/off, the symmetric straight-line brake lock, and facts-driven automated checks. Deferred to c4: tumble and crash camera, car-car contacts, grass, cockpit views if needed.

### 2026-12-02 23:05: S1-066 candidate c3 verified (fixed 50 Hz, original chase camera, classic HUD)

Evidence: sc/work/agent_s1_classic/20261202_2245_c3. Runtime build/classic_c3/bin/tse.exe SHA256 73973e95f852c9a2d59394424a9e07d6f45c57ae9959965351c01b9ae8767436. Verified by me: 282/282 Python tests; native unit test 132/132 after the clean-room fix (the c1/c2 unit test had used the Shadow's real record as its "synthetic" car; it was replaced by an invented car and no original values remain); arcade trace identical to the baseline.
- Fixed 50 Hz classic step with interpolated rendering; deterministic. Original near/far chase camera (orbit, travel-heading yaw lag, 76 degree vertical / 102.7 degree horizontal FOV, look point at 65% of the height via a view tilt). HUD readout 0.017 x speed (top 340). Accelerate on/off (> 0.196). Straight-line brake lock is symmetric (no yaw without turn history).
- Facts: 37 pass. SLD-01 at k = 0.7 was an error in the fact itself (the analysis side corrected it: slide window 15835-18616 units/s; c3 gives 15934). CAM-16 fails: the frame edges are 51.2/24.8 degrees from the axis instead of 45.4/28.7, because the view is tilted instead of using an off-centre projection (renderer change, not done). CAM-02 deviation: views on key C (F3-F6 are engine keys). 10 facts deferred (tumble, crash camera, contacts, cockpit).
- Video 20261202_230526_s1_classic_c3.mp4 (corner-1 key script): launch 0.02-2.05 s, slide 11.48-11.90 s at 222 -> 216 km/h readout, outward 13.1 m/s, body 0.16 rad, visibly sideways at 12 s under the travel-heading camera; no wall hits. Peak 2.82 GiB / 48 C / 60 W.
- Next: the owner drives c3. Deferred to c4: off-centre projection (CAM-16), tumble and crash camera, car-car contacts, grass, cockpit views.

### 2026-12-02 23:40: owner feedback on c3; runtime measurement of the original approved

Owner after driving c3: "il feeling è abbastanza diverso, la macchina mi sembra più reattiva ma non va in derapata, molto difficile mandarla in derapata" ("the feel is quite different; the car seems more responsive but it won't drift; it's very hard to get it to drift"). Objective gap: best lap 54.8 s in c3 (manual/records.json) vs 39.6 s in the owner's DOSBox recording of the original. Slide zones were verified to switch correctly on the classic autopilot lap. No log of the owner's drive was kept; future manual launches will capture telemetry.

Frame-rate check on the owner's recording: the image changes about 66 times per second, but with tearing (top-only and bottom-only updates), so the game's real frame rate is not measurable from video (probably about 35-45 fps). Note: the owner's dosbox_s1 run folder (game copy, config, recording) was found in the Windows Recycle Bin, deleted outside this session. It was not restored; this was reported to the owner.

Owner question: "non riesci a ricavare i dati a runtime dalla versione dosbox?" ("can't you get the data at runtime from the DOSBox version?"). Approved ("ok"): instrument the ORIGINAL running in DOSBox from outside. Read the emulated guest RAM through the DOSBox process (read-only), locate the player record and log telemetry frame by frame. Drive the original automatically with simulated key presses, from a fresh run copy of the game (sc/game untouched). Then compare it numerically with the classic model under identical inputs. This is behavioural measurement only, consistent with the no-code-reuse rule. The owner is warned that DOSBox windows will take keyboard focus during automated sessions.

### 2026-12-03 00:30: phase 1 runtime measurement: the original matches the spec

Harness: sc/work/agent_s1_runtime/20261202_2345 (findings.md; tools; logs/run1..run4). It reads guest RAM read-only from the DOSBox process; the player record is at guest physical 0x27D93C; keys go in through SendInput. Results:
- Under the owner's DOSBox settings the original runs at exactly 50 fps with f = 49 on every racing frame, so the table overrun never happens.
- Acceleration matches facts ENG-02 exactly (100 in 4.58 s, 200 in 9.98 s), and spec 6.1 frame by frame.
- The corner-1 slide follows the 16800 limit in all 538 checked frames; slide/drift targets and easings are exact. Peak body angle is 0.194 rad, slide speed 2153 units/s, duration 0.34 s.
- Minor differences are listed in findings.md section 6.
Conclusion: the classic core (which passes the same facts) is very likely right. The owner's lap-time gap (54.8 s vs 39.6 s) must come from elsewhere: walls/road edges, the engine's extra collision pass, opponents, camera/presentation.

Phase 2: apples-to-apples full laps with the SAME external controller on both. It is the harness's own algorithm: a bang-bang heading controller with full-lock key taps toward the track direction (error threshold 0.035 rad), long taps in the k > 0 corner. Measure lap time, wall/object contacts with positions, slides and speed traces.
- (a) The original under DOSBox: full laps of MAP1, no screenshots during measurement.
- (b) Classic c3 in the engine: the same controller as a headless test driver (clean-room implementer, given only the controller description).
- Then compare.

### 2026-12-03 01:10: phase 2 measurement of the original; candidate c4 (same-controller test) started

Original, harness follower controller (sc/work/agent_s1_runtime/20261202_2345/logs/p2_*, summary2.json, controller.md):
- Follower, 3 laps: 35.88 / 37.62 / 37.23 s; 18 wall contacts (high-speed outer-wall hits at the corner 3/4 exits, e.g. 19083 -> 12893 units/s), 4 opponent contacts (knockback 0.21 v).
- Taps, 2 laps: 38.92 / 32.52 s; slides in the k 0.98 and 1.0 zones (peak body 0.38 rad in the tunnel).
- 15 cornering slides, plus 17 brief k = 0.6 slides that ALL had a front wheel on grass (the grass load adds about 1900-3000). Grass is therefore a significant slide source missing from c3.
- Runtime confirmation of the left-only outward slide (a right-turn slide had a negative target but zero slide speed); the remaster stays symmetric by owner decision.
- Spin reproduced via brake + grass: 3.60 s, unwind rate exactly as specified. Brake-into-slide did not spin. BRK-01 was not measurable on MAP1 (walls).
- The lap counter is at player record +0x684; it ticks on entering marker 0's zone.
- The original's "track direction" comes from 320 fixed reference points (nearest point, piecewise constant), not the racing line.

Candidate c4 (clean room): a classic-only `--test-driver follower|taps` reproducing the same controller, using the 320 reference points as a local test data file (sc/work/agent_s1_classic/20261203_c4/reference/MAP1_refpoints.csv; never embedded or committed). Headless runs of 3 follower laps (with and without opponents) and 2 taps laps, to compare lap times, contacts and slides with the original. Grass (rough-ground load, jitter, brake spin) comes next.

### 2026-12-03 01:40: c4 same-controller comparison: the gap is track contact, not the car model

c4 (clean room): a classic-only `--test-driver follower|taps` identical to the original's harness controller, using the 320 reference points read at runtime. Evidence: sc/work/agent_s1_classic/20261203_c4. Runtime classic_c4 SHA256 4bcefb658ed2c3393e31155232404a77385a4d2342812c60fe1dbb51ba6bf28e. Verified: 282 Python tests, 168/168 native checks, arcade unchanged.

| run | original (DOSBox) | remaster c4 |
|---|---|---|
| follower laps | 35.88 / 37.62 / 37.23 s | 45.18 / 28.25 / 28.04 s (alone); 45.18 / 35.47 / 31.17 s (opponents) |
| wall contacts | 18 in 3 laps (hard outer-wall hits, about 19000 -> 12900) | 28 road-edge hits (mostly glancing, little speed loss) |
| k 0.6 slides | 17 (all with a front wheel on grass) | 0 (no grass) |

Every remaster run hits an engine scene object at 6.87 s (closing 30.5 m/s, to 0.6 m/s) and again near 21.8 s. These are the engine's own mesh/prop contacts, which do not exist for the player in the original (props are knocked away without slowing the player). This likely explains much of the owner's 54.8 s lap.

Diagnosis: the car core matches. The differences are the contact world:
1. engine scene/prop collisions that the original does not have;
2. road edges taken from the engine road model instead of the original's road-block polygons and obstacle wall lines (the original walls are further out and give harder hits);
3. missing grass.

Next: candidate c5, the original contact world in classic mode. The sidecar is extended, from the user's files, with drivable road-block polygons (rough flag from the name rule) and obstacle wall lines. The model gets the corner-probe walls and the grass effects. Engine prop/object contacts for the player are off in classic mode, and car-to-car contacts follow the original's two-circle rule. Then the follower comparison is rerun.

### 2026-12-03: OpenScreamer as a reference (card S1-067, backlog)

Owner: "aggiungi una card, https://github.com/NoiseOvOre/Openscreamer_GPU ... qui la fisica e tutto il resto sembrano fedelissimi all'originale, prendiamo spunto da qui per integrare l'engine" ("add a card ... here the physics and everything else look extremely faithful to the original; let's take ideas from it to integrate the engine"). Checked via the public GitHub API (no private data sent):
- NoiseOvOre/OpenScreamer_GPU: GPL-3.0; an OpenGL fork of ItsDanik/openscreamer. The repository holds only README and LICENSE; releases v1.0 and 1.01 are zips of about 1.6 MB.
- ItsDanik/openscreamer: GPL-3.0, "Screamer (1995, MS-DOS) reimplemented for Linux from the original program".
- Related GPL-3.0 projects: openscreamer_MiSTer, dennisbohn/screamer-remastered, AMIGAbench/amiscreamer.

Constraints recorded on the card:
- its logic is reconstructed from the original program, so reusing it would break the owner's no-RE-code rule;
- GPL-3.0 code in the product would force a GPL-3.0 release.

Default use: analysis-side behavioural reference (read it to confirm or complete the specs, and run it as a measurable oracle), with the clean-room implementer never seeing it. Integrating its code needs an explicit owner decision changing the rule and accepting GPL-3.0. Board revision 58.
- 2026-12-03 inspection (owner: "guarda bene, ci sono degli zip col source code" - "look carefully, there are zips with the source code"):
  - The OpenScreamer_GPU release assets (v1.0 cb93c64b..., 1.01 06f1f6f1...) contain only openscreamer.exe, DLLs and a launcher. GitHub's "Source code" zips hold only README and LICENSE (the repo never had code).
  - Upstream ItsDanik/openscreamer was cloned read-only to sc/work/external_refs/openscreamer_upstream/src (commit 96109a8d1b1d, 0.6.0b): C, 22 files, about 54.6k lines, plus docs/NOTES*.md.
  - Its tools/ are Ghidra decompilation scripts, so its code is the original program decompiled.
  - Nothing was built or executed. Recommendation: behavioural reference only (analysis side); awaiting owner confirmation.
- Owner decision 2026-12-03: "se c'è il codice sorgente sfruttalo" ("if the source code is there, make use of it"). Asked to choose, the owner picked "Read it, rewrite ourselves" (not "Integrate its code") and added "tanto poi lo modificheremo in qualche modo" ("we'll modify it somehow later anyway"). Answered: modifying copied code does not make it independent, so we do not start from copied code. OpenScreamer may now be read directly as a behavioural reference, also by the implementers, so the clean-room separation is no longer required for it. Copying, porting or line-by-line translation remains forbidden, and no GPL-3.0 code enters the product. DISTRIBUTION_POLICY.md updated. The running c5 agent was told it may consult the source for the contact world.

### 2026-12-03 01:30: candidate c5: the original contact world (verified)

Evidence: sc/work/agent_s1_classic/20261203_c5 (candidate.patch f4cf003c...; comparison.json; validation.json; sidecar v2 for all 12 tracks). Runtime classic_c5 SHA256 d014eb71ec305ab53543a777e4402207bf958922ac018f8c008233de46fa5cf6. Verified by me: 285 Python tests and 214/214 native checks; arcade unchanged. Copy check: no OpenScreamer function identifiers, and zero normalized long lines identical to OpenScreamer's port/src in the new engine files.

- OpenScreamer correction to the spec: MAPnOST.SPL places knock-over props; the real walls are the MMP wall segments.
- Sidecar v2: road-block faces (6636 on MAP1, 352 rough) and 48 wall polylines; validated against all racing lines.
- Model: the original corner-probe walls on that geometry; wheel heights from the original road faces; full rough-ground effects. The classic car is excluded from the engine's scene contact pass (the 6.87 s object stop is gone); car-to-car contact uses two circles. Tumble still deferred.

Same-controller comparison, MAP1 follower laps:
- original 35.88 / 37.62 / 37.23 s;
- c4 45.18 / 28.25 / 28.04 s;
- c5 37.94 / 33.91 / 31.92 s.

Wall hits in c5 are now hard (e.g. 19306 -> 12514). k = 0.6 grass slides: original 17, c5 18. Remaining gap: c5 laps 2-3 are 4-5 s faster (more, cheaper wall contacts; the car runs further out). Suspects: the push rule (OpenScreamer pushes per axis, c5 follows the spec), the missing tumble.

Video: 20261203_012414_s1_classic_c5.mp4 (follower test driver, 9 opponents, start from P10; slide with smoke at about 9 s). Next: the owner drives c5, with telemetry captured automatically (stdout log plus --trace).

### 2026-12-03 08:50: owner drove c5; new cards S1-068..S1-070

Owner: "molto meglio ma non è proprio uguale al 100%" ("much better, but not quite 100% the same"). Telemetry was captured (sc/work/agent_s1_classic/20261203_c5/manual: run.log, trace.csv). Best lap 35.92 s (c3: 54.8 s; original under DOSBox: 39.6 s), 3 laps, P6, 11 wall hits, 1 contact. Lap 1 includes several hours idle on the grid.

Reported defect: after the finish line the car swings. Cause: the remaster hands the car to its autopilot ("autopilot takes the car"), which oscillates with the classic model. Reference (OpenScreamer, read only): after the finish the original sets the throttle to 0 and the brake to 0.4, and the player keeps the steering. Fix planned for the next classic candidate (S1-066).

New cards (board revisions 62-64):
- S1-068: brake lights only on the round lamp units (the whole rear panel lights today); headlights must light the environment.
- S1-069: damage smoke much reduced, emitted from the engine bay (rear or mid vs front by car layout).
- S1-070: missing animated scenery and props (cones, giant helmet, display, trucks on the elevated road, aeroplane). Note that the stable S1 export currently passes --no-anim/--no-waterfalls pending acceptance; OpenScreamer documents the ANM/OST/CNG/SLA data (reference only).

### 2026-12-03 09:40: candidate c6 verified

Evidence: sc/work/agent_s1_classic/20261203_c6 (comparison.md/json, copy_check.json, move_fit.txt, wall_geometry_*.txt, crash_check/, timeout_check/, sidecar v3). Runtime classic_c6 SHA256 5f04f23887f0975b1cd6a559d4ea43a6cfa0d10c3e052213e7a60a0902f28905. Verified by me: 287 Python tests, 251/251 native checks, arcade unchanged; my own copy check finds 0 long lines identical to OpenScreamer.

Changes (source per item in the c6 plan section):
- After the finish: throttle 0 and a brake-key ramp to full, steering kept, no autopilot (measured: the original stops in 1.43 s from 7445 units/s; c6 in 1.33 s from 7487).
- Checkpoint clock (15 s start; at lines and checkpoints remaining/5 + bonus, NORMAL = B file) and time-out handling; classic HUD countdown.
- Sidecar v3: original wheel anchors, checkpoint flags, bonus times, road-direction points.
- Probes and grass wheels use the original wheel anchors (half track 226 vs the drawn 294 units; this explains the wall geometry).
- A wall hit keeps the slide speed decaying.
- Movement uses the pre-hit speed in the step after a hit.
- Crash tumble and crash camera.
- Rigid classic body.
- CAM-16 not done (a renderer-wide change).

Same-controller laps (original / c5 / c6):
- follower 35.88/37.62/37.23 vs 37.94/33.91/31.92 vs 41.53/36.73/34.59;
- taps 38.92/32.52 vs 36.32/28.12 vs 37.74/35.99.

Hard wall events (count / hit frames per event / speed kept): original 10/2.2/0.447, c6 11/1.73/0.572. Open measurements on the original: time-out, tumble, and a two-probe wall hit.

Video: 20261203_093537_s1_classic_c6.mp4 (windowed check OK; checkpoint clock on the HUD). Next: the owner drives c6 with telemetry.

### 2026-12-03 10:00: owner verdict on c6; classic mode promoted to main (opt-in)

Owner after driving c6: "un po' meglio, diciamo che sarebbe da migliorare ma per ora è accettabile" ("a bit better; let's say it could still be improved, but for now it's acceptable"). Owner telemetry: sc/work/agent_s1_classic/20261203_c6/manual. Promoted as a tested, runnable increment:
- staging commit b02da71, cherry-picked to main as 01280c8 "Add the opt-in classic Screamer 1 driving mode";
- src/tools/shaders/build.bat are identical to the verified classic_c6 sources (runtime 5f04f238..., 287 Python tests, 251 native checks, arcade trace identical).
The classic mode is opt-in (`--driving classic` plus a local `--driving-data` sidecar). The default is unchanged and the owner's installed TSE is untouched. No test reference data, original data or third-party code was committed. Board: S1-065 -> verification; S1-066 stays in progress for the remaining improvements.

### 2026-12-03 10:50: classic model as the S1 product default; staged candidate d1 (owner "1 ok")

Plan: [20261203_101040_s1_classic_default.md](20261203_101040_s1_classic_default.md). Evidence: sc/work/agent_s1_default/20261203. Not activated in the owner's installation.

- Generation: recipes s1-map1-shadow-realesrgan-v5 (SHA256 27b573c73a97bd6a114a5d0b4a4a9b012ce4d452bc82dd168c727941319b33da) and s1-map1-shadow-cpu-v6 (c12d4340162abaa93f9765bdbdb58fe3066640b39522349e2fc28fb6ea923a94) add DATA/GEN.DAT (the car records; every other member the sidecar reads comes from DATA/MAP1.DAT and GFX/MAP1H.DAT) and pin tools/s1_drive_data.py; v4 and CPU v5 are unchanged. A fourth worker stage writes MAP1_drive.json; the generator checks format, version, track and that each named source equals the extracted member; content.json names it (driving_data), generation.json records its SHA256 and source identities (member, SHA256, archive).
- Installer: optional driving_data in the content receipt, named <track-stem>_drive.json, inventoried, read with the engine's sidecar reader and of the content's track, at staging, activation, --install-check and every launch; carried into version.json and the index (sets[].driving_data). Older content stays valid.
- Decision (src/DrivingChoice.*): explicit --driving wins (arcade = development override); else an original S1 track with the content's driving data drives classic; S1 content without it keeps the arcade model with one log line; other tracks and network races stay arcade. The menus pass --driving-data (quick race, time trial); a race without it takes the data its --content-index lists for its track, so direct races from the installed tse.exe use it, also behind the owner's older root bootstrap (activation does not replace the root tse.exe). The arcade model is unchanged (arcade autopilot lap 40.44 s as before).
- Build default_d1, runtime cc24d4913502ce18c292a8c6a939fd49a20450499f646099c68042f54a77af36: 297 Python tests (17 regression modules + test_s1_drive_data), native unit test 266/266.
- Fresh v5 Real-ESRGAN generation behind the GPU gate (182.7 s): all 10 accepted C5 payload files byte-identical; the only new file is MAP1_drive.json (b130542c..., byte-identical to the c6 sidecar); receipts change (GEN.DAT input and extraction, recipe identity, tool hashes, the drive stage's imports). 51 original files unchanged.
- Isolated installation sc/work/agent_s1_default/20261203/d1_installation, version candidate-d1-20261203 (with the older-content version candidate-d1-legacy-20261203 and a second root initialised by the owner's bootstrap build): 23 native checks pass: integrity, installed menus (quick race, time trial) carrying --driving-data, the menu's launch command run as a headless race (classic, 41.49 s), a direct classic race (log "driving model: classic S1 ... data ...\content\MAP1_drive.json"), --driving arcade override, the older content (arcade with the explicit line), rollback, and the old-bootstrap upgrade path (classic). The owner's TSE and the AppData profile are unchanged.
- Left for the main session and the owner: windowed check and video; activation of the owner's installation (stage d1 with the new tse.exe into TSE, then --install-activate).
