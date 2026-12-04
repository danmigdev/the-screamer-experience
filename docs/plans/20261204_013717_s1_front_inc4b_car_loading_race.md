# S1-072 increment 4b: the original Screamer 1 CAR SELECTION, LOADING and the classic NORMAL GAME race

Created 2026-12-04 01:37:17. Board card S1-072, second half of increment 4 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc4b` at `3fb0339` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261204_inc4b/` (local only). Builds on increment 4a
([plan](20261204_002509_s1_front_inc4a_name_track.md)).

Increment 4 is complete with this half: MAIN -> NAME -> TRACK -> CAR -> LOADING -> race.

## Rules

- How the original's car screen, loading and race start look and move comes from measurements of the original running
  under DOSBox (guest-memory reads, the DOSBox DAC, its own audio recording, screenshots of the DOSBox window only)
  and from the user's own data files read at run time. Never from the original's code; OpenScreamer is not used for any
  value.
- Every word, picture, stat, sprite and model is read from the user's local pack and content at run time (MENU.TXT,
  CARDAT.TXT, the race cars of the track's content, LOADnH); code, tests and fixtures carry none of them (tests use
  invented data).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`, at
  most 4 threads, one heavy job at a time.
- DOSBox: at most two short sessions, started by the waiter (terminal in front, owner idle 15 s, no build of this
  agent running); keys only while DOSBox is already in front; screenshots of the DOSBox window only while it is in
  front; nothing to the speakers (SDL's disk driver); a fresh game copy, deleted afterwards.

## Steps

- [x] 1. Read the inventory, increment 4a, 3b's sound and race plumbing, the policy; worktree, junctions, output folder.
- [x] 2. Measurements: 4a's session 2 (the car screen's records, camera, framebuffers, sounds); DOSBox session 3
      (the slide between cars, the other cars' stats, the input gate, LOADING, the race's fade-in).
- [x] 3. Pure models: the car row (`S1CarChoice`, `S1CarRow`), CARDAT parsing, the roster, the loading hold and fade.
- [x] 4. Scene: the HD race cars of the track's content in the menu scene (background load, renderer reload), lit
      by the engine (RT reflections on the paint, RT shadows) on the car screen only; LOADnH as the screen picture.
- [x] 5. Front end: TRACK -> CAR -> LOADING -> the classic NORMAL GAME race -> back to the S1 main page; ESC paths;
      the profile's last car.
- [x] 6. Overlay: title, name, transmission, MAX SPEED, GRIP and ACCELERATION bars, arrows; LOADING.
- [x] 7. Race: the 0.5 s fade-in (picture and volume) after the loading hold; the grid (R2); nine opponents.
- [x] 8. Tests: native, menu scripts, profile round-trip; build; full regression; staging; race byte-identity.
- [x] 9. GPU: screenshots against DOSBox, the 15 s video with sound.
- [x] 10. Inventory update, candidate.patch, files.txt, report.

## Measurements of the original

Sources (local only, `sc/work/agent_s1_front/20261204_inc4b/`): 4a's DOSBox session 2 (`20261204_inc4a/dosbox/s2`,
77.53-87.0 s: the car screen on its first car, the car records in its guest watch segment 3, the camera block, 10 Hz
framebuffers, the DAC) and this increment's session 3 (`dosbox/s3`, below: 27 keys from the attract skip through the
name ring and the track row to the car screen, twelve moves along the car row, ENTER, LOADING, the race start, ESC,
PLAY AGAIN? NO, the main page; the car records at 60 Hz, the camera block, the framebuffers, the DAC, DOSBox's own wave
capture, 804 screenshots of the DOSBox window). Analysis scripts: `an/*.py`. The game's displayed frame is its back
buffer from guest 0xDC60 (0xD000 less 32 bytes, plus 5 rows: the offset that matches the DOSBox screenshots to within
2-7 levels on three screens; 4a's screenshot-based places were checked against it). The menu runs at 50 frames per
second.

| What | Measured | Evidence |
|---|---|---|
| Car records | 14 records of 512 bytes from guest 0x9C2B8: entry k has the menu model k / 2 + 1 (1, 1, 2, 2 ... 7, 7), its place (-4000 k, 0, 2900), one turn angle shared by all; a flag word alternating between the automatic and the manual (their paint jobs) | guest watch, s2 and s3 |
| Spin | all cars turn together at 511-512 of 2048 per second (one turn in 4 s; rms 3.4 units over 9.4 s), from 512 at the screen's first frame (then +56 as the second frame comes 0.11 s later: the screen's loading) | car records, s2 |
| Camera | the camera block at (-4000 k, 500, 4100), pitch -128 of 2048 (22.5 degrees down), yaw 0, for car k; the projection: the race lens (focal 256 of the 400 lines) from an eye 128 units behind the camera point (the race projection's, `src/ClassicCamera.h` [5]): our HD race car's silhouette at five angles then matches the original's car within 1-3 units on its left, right and top edges (widths 0.98-1.00, heights 0.89-0.99 of the original's; from the camera point itself: 13-21 % too wide) | camera block s2, s3; `an/heights.py` on angle-matched GPU shots (`shots4`) |
| Slide | RIGHT / LEFT: the camera to the next car in 1 - (1 - t / 1.053 s)^4 (the track row's: 295, 574, 836 ... of 4000 units at 50 Hz), starting 2 frames after the key | camera block, s3, 12 slides |
| Input gate | a second RIGHT 0.12 s after the first: not taken; RIGHT held 1.5 s: one move (no repeat); presses 1.5 s apart: each taken; the row stops at the twelfth car (the four RIGHTs past it: no move) | camera block, s3 |
| Arrows | MENUH.SPR/0 at (17, 200), /1 at (477, 200): the track row's places; shown towards the other cars; the side pressed lit (/2, /3) 0.1-0.42 s after the key | framebuffers s3 (sprite matched), as 4a |
| Layout | title CAR SELECTION in MENUH.FNT/3 centred, ink rows 4-53 (as the name ring's and the track row's: 4a's 3 corrected to 4); the car's name in MENUH.FNT/0 centred, ink 68-84; AUTOMATIC / MANUAL TRANSMISSION in MENUH.FNT/0 centred, ink 292-308; MAX SPEED, GRIP, ACCELERATION in MENUH.FNT/1 at x 161, ink 332, 350, 368; the speed and KMH from x 353; the bars MENUH.SPR/4-8 (GRIP) and /9-13 (ACCELERATION: the value's 1..5 lit steps) at (352, 350) and (352, 368); all through ramp 2 of MENU4H's palette; our CPU preview of the layer matches every ink box to the unit | framebuffers s3, `an/cmp_layer.py` |
| Stats | CARDAT.TXT's entries in order, six lines each: name, gearbox (0 automatic), MAX SPEED km/h, GRIP 0-4, ACCELERATION 0-4, a flag (the Bullet's); the screen shows entry k's values (checked on three entries: the speed as written, each bar with the value + 1 steps lit) | screenshots s3 against the user's CARDAT.TXT |
| Ground shadow | none: the pixels under the car keep the picture's own levels at every angle (median ratio 0.98-0.99) | framebuffers s3, 24-27 s |
| Screen change | ENTER on the track row: black at once, the car row fades in linearly at 1.51 of full per second (0.67 s) from its first frame 0.15 s into it (the name ring's and the track row's clock); ESC: back to the track row | DAC s3, 23.0-23.7 s |
| Sounds | a move MENU7 (NCC 0.72-0.84, every move); the end of the row, the refused presses, ENTER on the track row and on the car: silent; after the race, PLAY AGAIN? NO: MENU1 as the main page opens | wave capture s3, `an/an3_sounds.py` |
| LOADING | ENTER on the car: the track's LOADnH picture with its palette at once (0.06 s after the key, no fade); LOADING in MENUH.FNT/3 centred, ink rows 160-209, through ramp 0 of the picture's palette; held while the race loads (0.55 s here); then the picture fades out linearly over 0.5 s, black, and the race fades in linearly over 0.5 s (126 levels of 63 per second) | DAC s3 57.4-59.4 s, framebuffer 58.0 s |
| Race start | the player's car behind the opponents (position 10; phase 3's grid measurement); the start lights after the fade-in | screenshots s3 59-71 s, phase 3 |

Not measured: the gate's exact length (a press between 0.12 s and 1.5 s after a move); the Bullet's entry (locked on a
fresh copy: never in reach); a manual car's race (the session raced the last car of the row, a manual, without
driving); the reversed tracks' pictures.

## Behavioural constants

The car row's layout, spin, camera, slide, gate, light, the LOADING word's place and the fades are the original
programs' own behaviour, measured at run time (none of the user's data files holds them). "KMH" after the speed is a
word of the original's program (none of the user's extracted text files holds it; the screenshots show it). The car
names, gearboxes, speeds and bar values are read from the user's CARDAT.TXT at run time; the words AUTOMATIC / MANUAL
TRANSMISSION, MAX SPEED, GRIP, ACCELERATION, CAR SELECTION and LOADING from the user's MENU.TXT; tests use invented
data.

## Design

- **Model** (`src/S1Select.*`, pure): `S1CarStatsFrom` (CARDAT's entries), `S1CarChoice` (the row's state: the gate, the
  light, the slide), `S1CarRow` (the scene: the cars at their places, the spin, the camera with the eye 128 units back),
  `S1RaceStart` (LOADING's hold until the race's frames are steady, its 0.5 s fade-out, the race's 0.5 s fade-in; a
  recording holds 0.5 s).
- **Race cars** (`src/S1RaceCars.*`): the car models of the track's .scrm (body, glass, wheels) and their HD materials,
  compacted (the cars' atlas rows, their HD rectangles with gutters), the body's normals smoothed and its glass split
  as in the race (`SmoothCarNormals`, shared with `src/ScreamerScene.cpp`, the same arithmetic).
- **Scene** (`src/S1MenuScene.*`): `AddCars` appends the cars to the menu objects (vertices, indices, atlas rows, one HD
  atlas: the menu's above, the cars' below); the cars drawn as in the race (the clear-coated body, the glass look, the
  wheels at rest), two on each side of the camera's; the pictures MENU4H and the track's LOADnH decoded when first
  shown. `Renderer::ReloadScene` uploads the scene again (geometry, atlas, HD) and drops the old BLAS (the draws' are
  built again as they are first traced).
- **Menu session** (`src/main.cpp`): the cars of the likely track read on a worker thread from the session's start (the
  profile's last NORMAL GAME track, else the first installed one); the car row's first frame black (as the original at
  the key), the next takes the cars (waiting for the worker if needed) and the row fades in; ray-traced shadows and the
  paint's reflections on the car row only.
- **Front end** (`src/Frontend.*`): `ScreenId::S1Car`, `S1Loading`; ENTER on an installed track opens the car row on the
  profile's last car; LEFT / RIGHT (new presses only: `MenuEvent::repeat`), ENTER, ESC as measured; a car is drivable
  when its HD race model is in the track's installed content, the track has classic driving data and the car is an
  automatic; the others are refused with the remaster's line (CAR NOT INSTALLED, MANUAL GEARBOX NOT AVAILABLE, CAR
  LOCKED); ENTER on a drivable car keeps the car and the track in the profile and launches the NORMAL GAME race: the
  classic race, LAP NUMBER, DIFF., DETAIL, MUSIC, nine opponents, the player in the last grid slot (`--player-slot`),
  the track's own sky, `--s1-race-start N`; LOADING is the menu session's last frame; after the race the S1 main page.
- **Race** (`src/main.cpp`, `src/Race.*`, `src/ScreamerScene.*`): `--s1-race-start N` draws LOADnH and LOADING over the
  race's first frames, then the fades (display space, as every S1 fade; the music's level with the picture's), the
  race's clock held until the fade-in; `--player-slot N` puts the player on slot N (single-player), its model in that
  slot's place of the model list (`PutModelAt`); level cars on the grid are ordered by slot in the HUD's position.
- **Profile**: `car` (CARDAT entry, fresh 0) and `track` (1..6, fresh 0: the settings' last S1 track as before).
- **Manual gearbox: refused for now.** No behaviour of the original's manual gearbox was measured (the session raced a
  manual without driving it); implementing gear keys from CARS.DTR alone would be guesswork in the classic model, so the
  manual entries stand in the row and are refused with the remaster's line. The automatic races are untouched.
- **Second paint jobs**: the race content's HD pack holds the cars' first paint job only (the materials the exported
  race cars use); the manual entries show their model with its first paint job until a content recipe adds the second
  ones (an open point; no content change in this increment).

## Open points

- **Second paint jobs** (owner's call on the way): the race content's HD pack holds the cars' first paint jobs only, so the
  manual entries (the original shows each model's second paint job there) show their model's first one. Giving them
  their own needs a content recipe revision (the second frames of the cars' paint materials exported and upscaled:
  Real-ESRGAN v9 / CPU v10), not done here (the brief prefers no content change).
- **Manual gearbox** (S5): refused for now; it needs a measurement of the original's manual cars (gear keys, the shift
  points, the revs) before the classic model takes gear keys.
- **Cars that cannot be driven yet**: shown and refused with the remaster's line (CAR NOT INSTALLED, MANUAL GEARBOX NOT
  AVAILABLE, CAR LOCKED), as 4a's tracks; the owner's default for them awaits confirmation with the tracks'.
- The input gate after a move is inferred between the measured 0.12 s (not taken) and 1.5 s (taken): 0.4 s, the track
  row's. A held key's repeats move nothing (measured), so the gate matters only for quick double presses.
- The race's end: the remaster's results screen stands in for the end screen and PLAY AGAIN? (increment 5); CONTINUE,
  the pause menu's QUIT TO MENU and the results all return to the S1 main page; RACE AGAIN / RESTART show LOADING again
  (the original's PLAY AGAIN shows none: increment 5).
- The start lights keep the remaster's 3 s countdown (R3, not this increment's); the race's HUD is the remaster's
  classic one.
- The menu lens (pages, ring, track row) keeps the camera point as its eye; the car row uses the race projection's eye
  128 units back (it fits the original's near car within 1-3 units). Applying it to the other menu screens (4a measured
  their near cubes 5-6 % large) is a later look pass.
- The cars' red reads a little darker than the menu car's (the race content's own textures, owner decision 6).

## Log

### 2026-12-04 01:37

- Worktree `wt/s1-front-inc4b` (detached at 3fb0339) with junctions `game`, `third_party`, `work`.
- 4a's session 2 (`20261204_inc4a/dosbox/s2`, 77.53-87.0 s: the car screen with a double LEFT, a held LEFT and ESC,
  all on the first car) read again: the car screen's camera block, its 14 car records (guest 0x9C2B8 + 0x200 k), the
  framebuffers at 10 Hz and the DAC.
- DOSBox session 3 prepared (`dosbox/measure_car_loading.py`, a copy of 4a's session script with the car sequence and
  the car records logged at 60 Hz); its waiter (`dosbox/wait_and_run.py`, 4a's, plus: no launch while a build, an
  engine run or an encode of this agent runs) started at 01:51 with a 45 minute limit.

### 2026-12-04 01:51-01:53: DOSBox session 3 (`dosbox/s3`, 80.4 s)

- Started by the waiter at 01:51:50 (the terminal in front, the owner idle, no build running); DOSBox came to the front
  by itself and stayed there (no screenshot dropped). A fresh copy (no CHOICE.DAT), the CD image read-only, SDL's disk
  audio driver, DOSBox's own wave capture (Ctrl+F6 at 7.5 s, sent while in front).
- 27 keys after the capture key: the attract skip, NORMAL GAME, ENTER on the name ring, ENTER on the first track; on the
  car row RIGHT, RIGHT, LEFT, a double RIGHT 0.12 s apart, RIGHT held 1.5 s, twelve RIGHTs 1.5 s apart (to the end and
  past it), ENTER (LOADING, the race on the last car of the row); in the race ESC (PLAY AGAIN?), DOWN, ENTER (NO: the
  main page), ESC (quit to DOS). The script closed DOSBox after it.
- All 804 screenshots checked (contact sheets `analysis/s3_sheet_*.png`): every one shows the DOSBox window only (its
  start-up screen, its DOS prompt, the game). None had to be deleted. The fresh game copy was deleted after the analysis.

### 2026-12-04 01:55-02:35: implementation, first checks

- Measurements, constants and design above. Builds `inc4b` (worktree), `test_s1_menu` 238 checks (186 + 52); the menu
  scripts against 4a's installed index: the new `s1_car_loading.txt` 76 checks, `s1_name_track` 81 (82: its stand-in
  part became the car row and LOADING), `s1_options` 96 (98: its three NORMAL GAME passes go through the car row now),
  `s1_boot`, `s1_attract`, `s1_menu`, `selector` unchanged, all passing; `test_s1_front_flow` 12 tests (11 + 1; an
  invented CARDAT.TXT and driving-data path in its synthetic content; previews 4 x 22).
- The framebuffer's displayed offset found (0xD000 - 32 + 5 rows); with it the 4a title (ink rows 4, not 3) and track
  name (324, not 323) places are one row lower: corrected for every select screen.
- GPU (behind the gate, free each time): `shots1`-`shots4` (the car row at 4:3, 16:9, 21:9, at the spin phases of the
  original's frames, LOADING); the car's framing settled on the camera block with the race projection's eye 128 units
  back (above); `race1` (the S1 race start recorded: LOADING held 30 frames, its fade-out, the race fading in from frame
  60 to 90, the player in slot 9: "you drive car 9 (P10)"). The HUD showed POSITION 1 on the grid (every car level at
  progress 0): level cars are now ordered by slot (the pole's player keeps 1).

### 2026-12-04 02:35-03:00: regression, staging, races, video, performance

- `regress1` (`build_and_test_inc4b.py`: 4a's main template with the worktree as REPO, BUILD_NAME inc4b_final,
  s1_car_loading.txt required on the installed index), runtime `49b98a755d722a5ca1b8ae7f69cde070b45cc9f235e742d59b5035f73af1748f`,
  sources unchanged during the run: **PASS**. Native test_classic_driving 328, test_frontend_pack 41, test_s1_intro 107,
  test_s1_attract 50, test_s1_menu 238 (186 + 52), test_s1_sound 62; Python 365 tests (364 + 1), 0 failures, 0 errors,
  0 skipped. Installed index: selector 24, s1_boot 42, s1_attract 37, s1_menu 89, s1_options 96, s1_name_track 81,
  s1_car_loading 76, multiplayer 18, all passing; the development-content scripts at the baseline's counts
  (content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4, time_trial_s2 8, video_script
  6, world_tour 12). Emulated development index: every script passes but the six that need the pack (s1_attract,
  s1_boot, s1_car_loading (new), s1_menu, s1_name_track, s1_options).
- Changed existing checks: `s1_name_track.txt` (82 -> 81): ENTER on the installed track opens S1 CAR ROW (was the QUICK
  RACE stand-in), ESC back to the track row (silent), ENTER on the first car launches the race with LOADING, after it
  the S1 main page (was the stand-in setup); its header. `s1_options.txt` (98 -> 96): its three NORMAL GAME passes go
  ring -> row -> car row -> race (no stand-in setup, no `select start`), and the race returns to the main page (no ESC
  from the setup); its header. `test_s1_front_flow.py`: an invented CARDAT.TXT and a driving-data path in the synthetic
  content, a new test for s1_car_loading.txt, the preview count 4 x 20 -> 4 x 22 and two file checks. `test_s1_menu.cpp`:
  52 new checks (the cars' data, the row, the race start, the profile). The 4a title and track-name rows (3 -> 4, 323 ->
  324) moved by one row (the exact displayed frames).
- Isolated installation `stage_inc4b2` (gen_v8b with this runtime): 165 generated files installed byte-identical; the
  installed check lists the pack and the camera posts as before. **No content change.**
- Races (`racecmp1` with the development build, `racecmp2` with the final runtime: `compare_race_inc4b.py`, 3fb0339's
  runtime e5b80746... against this one, gen_v8b's MAP1, 75 s headless): byte-identical traces (the wall clock left out)
  and step logs for the classic race (trace 80b8afad..., steps d4415281...), with --difficulty normal, pro and rookie
  (PRO exits 1 on the known sim-only body check in both runtimes, identically), arcade driving and the default race
  (trace 006b8431...). A headless NORMAL GAME race with the player in slot 9 (`slot9`): "you drive car 9 (P10)",
  position 10 on the grid, the race runs.
- GPU (behind the gate, free each time): `video1`, the milestone video
  `docs/videos/20261204_025332_s1_front_inc4b_car_loading_race.mp4` (1920x1080, 60 fps, 15.0 s, H.264 + AAC 48 kHz
  stereo; SHA256 ad0682d22583ed0085918d5e3ab40259cc9baa48ab3f3c3393a1cc6d0233504f): the installed version's runtime
  with the launcher's arguments, from the sc checkout (the CD image's songs). Its 15 s: the track row, black, CAR
  SELECTION fading in on the first car (the first model's HD race car, its stats and bars), RIGHT (MENU7, the slide, the
  neighbour in view, the manual with its refusal hint), RIGHT (the second model's HD race car, CAR NOT INSTALLED), LEFT,
  LEFT, ENTER (silent): LOADING (LOAD1H), its fade-out, the race fading in with 1/5 laps (LAP NUMBER 5 set before the
  cut), POSITION 10, the countdown, the start. `check_video_audio.py`: MENU7 at the four moves (NCC 0.74-0.91), ENTERs
  silent (0.12-0.25), silence under LOADING, the race song fading in; peak 0.917, no full-scale sample; the MP4's audio
  15.0 s, correlation 0.997 with the WAV's cut. `analysis/video_vs_dosbox.png`: six moments next to session 3's frames.
  `perf1`: the car row in real time at 1920x1080 with its ray tracing: frame times avg 16.84 ms, p99 16.75 ms (the 60
  per second cap holds; one 169 ms start-up frame: the cars' BLAS), the GPU settling at about 30 W (peaks 2706 MiB,
  47 C, 39 W).
