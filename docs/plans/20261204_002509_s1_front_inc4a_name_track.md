# S1-072 increment 4a: the original Screamer 1 ENTER YOUR NAME ring and TRACK SELECTION

Created 2026-12-04 00:25:09. Board card S1-072, first half of increment 4 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc4a` at `dd8f1c5` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261204_inc4a/` (local only). Builds on increments 3a
([plan](20261203_203025_s1_front_inc3a_menu_scene.md)) and 3b ([plan](20261203_215011_s1_front_inc3b_sounds_options.md)).

Split of increment 4: **4a** (this plan) the name ring and the track row in the menu scene, the profile's name and
unlock level, until 4b ENTER on an installed track continues to today's NORMAL GAME stand-in race. **4b**: the car
screen with the HD race cars, the LOADnH loading picture, the race.

## Rules

- How the original's name ring and track screen look and move comes from measurements of the original running under
  DOSBox (guest-memory reads, the DOSBox DAC, its own audio recording, screenshots of the DOSBox window only) and from
  the user's own data files read at run time. Never from the original's code; OpenScreamer is not used for any value.
- Every word, picture, letter texture and maquette is read from the user's local pack at run time; code, tests and
  fixtures carry none of them (tests use invented data).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`.
- DOSBox: at most two short sessions; keys only while DOSBox is already in front, never forcing focus; screenshots of
  the DOSBox window only while it is in front; nothing to the speakers (SDL's disk driver).

## Steps

- [x] 1. Read the inventory, increments 3a-3b, the policy; worktree, junctions, output folder.
- [x] 2. Measurements: increment 3a's recording of the name ring (guest memory, DAC, screenshots); DOSBox session 2.
- [x] 3. Pure models: the name ring and the track row (`src/S1Select.*`), their headless tests.
- [x] 4. Scene: the ring cubes, the maquettes, the camera anywhere, the picture per screen (`src/S1MenuScene.*`).
- [x] 5. Front end: NORMAL GAME -> NAME -> TRACK -> the stand-in race; ESC paths; the profile's name and unlock level.
- [x] 6. Overlay: the titles, the name and its dash, the arrows (lit on a move), the track name, the not-installed line.
- [x] 7. Tests: native, menu scripts, profile round-trip; build; full regression; staging; race byte-identity.
- [x] 8. GPU: screenshots against DOSBox, the 15 s video with the menu sounds.
- [x] 9. Inventory update, candidate.patch, files.txt, report.

## Measurements of the original

Sources (local only, `sc/work/agent_s1_front/20261204_inc4a/`): increment 3a's DOSBox recording of the name ring
(`20261203_inc3a/dosbox/s1`: the menu's object records 120.4-124.0 s at about 28 Hz, the camera block at 60 Hz, the
DAC, 10 Hz screenshots; no key on the ring), and this increment's DOSBox session 2 (`dosbox/s2`, below: 38 keys through
the ring, the track row and the car screen, the object records and camera at 60 Hz, the maquettes' records, the DAC,
DOSBox's own audio recording, 964 screenshots of the DOSBox window). Analysis scripts: `an_*.py` (3a data), `an2_*.py`
(session 2). The objects are the same 160-byte records as the pages' (position x y z, three angles in 2048ths of a
turn); the maquettes are 288-byte records of the same layout. The menu runs at 50 frames per second.

| What | Measured | Evidence |
|---|---|---|
| Ring layout | 26 cubes A..Z, letter n at angle n/26 of a turn (A at +z, B at (-837, 3398), N at (0, -3500)), radius 3500, at rest 160 up; each turned 716 of 2048 about its horizontal axis (dim face up and out), then its angle about the vertical | records, 3a 123.0 s and s2 18-60 s |
| Chosen letter | turned as the camera (1844, i.e. -204, and its yaw): its bright face to the camera; on a letter change the new one turns 716 -> -204 and the old -204 -> 716 together, from the key on, at 82 per frame (4100 of 2048 per second, the pages' turn rate), about 0.22 s | records, s2 18.9-21.0 s |
| Ring camera | at the chosen letter's angle, radius 4500 (G: (-4467, 1800, 542), yaw 472), 1800 up, pitch -204 (35.9 degrees down); the race lens of the pages (focal 256 of 400 lines) | camera block |
| Camera walk | one letter in 6.25 frames (12.6 of 2048 per frame: 8 letters per second), in a straight line between the two letters' camera points (G -> H: x stays -4467, z 542 -> -542 evenly), the yaw turning evenly; a second press 0.12 s after the first walked two letters without a stop; a 1.51 s hold walked 13 letters (D -> Q) without stopping | camera block, s2 19.0-48.1 s |
| Alphabet | LEFT / RIGHT turn the ring one letter, round past A to Z and back (G -> F -> ... -> A -> Z, Z -> A); the letter goes to the position being entered | screenshots, records |
| Positions | UP / DOWN move the position, not past the first or the last (no move, no sound); the ring stays on its letter: RIGHT at the second position of ARA gave ABA (the ring's next letter, not the position's) | screenshots s2 32-43 s |
| Drop-in | each cube falls from 2900 (B, D, F ...) or 2400 (A, C, E ...) above its rest height in half an arc, then bounces in arcs of 0.90 s, each arc 0.4 of the one before less 96 (2900 -> 1064 -> 329 -> 35, 2400 -> 864 -> 249 -> 3), then rests; A first, each cube 0.0408 s after the one before, the same order whatever the chosen letter | records of 25 cubes in 3a and s2 (2 entries each); least squares of the arcs |
| Screen clock | the ring and the track row appear at once (the screen before goes black at the key, no fade-out), then fade in linearly, 1.49-1.55 of full per second (0.67 s), their first frame 0.15 s into it (level 0.1-0.26); the drop-in on the same clock (A starts 0.02 s in) | DAC, 4 entries |
| Name layout | the title in MENUH.FNT/3 centred on x 320 at the top (ink from y 3.3); the name in MENUH.FNT/2, letters centred at x 284.5, 329, 373.5 (ink from y 151.7); the dash ('-' of MENUH.FNT/2) under the position, its ink from x 274, 316, 358 and y 190.8; all through ramp 2 of MENU2H's palette | screenshots (GRA, ZRA, ABA, ARA, QBA), ramp matcher error 1-5 |
| Track row | the maquettes AMAPn 40000 apart along -x (the row's first at 0), at height 0 and depth 2900, all turning together at 256 of 2048 per second (8 s a turn) from 512 each time the screen opens; the camera at (-40000 k, 4800, 13000), pitch -204, yaw 0 | maquette records (guest dumps, watch segments), camera block |
| Unlock | a fresh copy's row stops at the third track (RIGHT past it: no move, no sound); the original keeps all twelve maquettes in memory, 40000 apart, the locked ones out of reach and never in view | camera block, guest dump at 58.7 s |
| Slide | 1 - (1 - t/T)^4 with T = 52.64 frames = 1.053 s (rms 1e-5 of the way over 51 frames, two slides) | camera block |
| Arrows | MENUH.SPR/0 left at x 17, /1 right at x 477, y 200 (ink 18-162 and 478-622, 201.7-255.8); shown towards the other tracks (none left of the first, none right of the last), changed at the key; the side pressed lit (/2, /3) for about 0.4 s (lit at 0.08-0.38 s, not at 0.48 s) | screenshots s2 61-66 s |
| Track name | TRACKDAT.TXT's name in MENUH.FNT/2 centred on x 320, ink from y 323.3, changed at the key; title as the ring's; ramp 2 of MENU3H's palette | screenshots |
| Sounds | ring: LEFT / RIGHT silent (19 keys, the hold too); UP / DOWN MENU6, silent at the ends; ENTER silent; ESC MENU1 (the main page opens). Row: LEFT / RIGHT MENU7, silent at the ends; ENTER silent; ESC silent (back to the ring). Car screen: ESC silent | DOSBox's wave capture, NCC 0.66-0.96 heard, 0.13-0.22 silent |
| Back | ESC on the ring: black at once, the main page fades in from outside (1.6 s, the logos); ESC on the row: the ring again (dropping in, on the name's first letter, position 0); the name is kept as entered (QBA after ESC and NORMAL GAME again) | DAC, screenshots |
| ENTER on the row | went on to the car screen (no locked track can be reached: no refusal to measure) | screenshots, camera |

Not measured: a locked track's refusal (the row never reaches one); the row's input gate itself (the quick double press
and the hold landed on the car screen's first car, which does not move left); the arrow's light beyond 0.38-0.48 s.

## Behavioural constants

All of the numbers above are behaviour measured at runtime, none read from a data file of the user's: the ring and
row layouts, timings and camera are the original programs' own placements (the menu objects' files hold only their
shapes). The fresh name GRA (a fresh copy shows it; none of the 726 extracted members of the user's archives holds a
standalone GRA: `analysis` search) and the fresh unlock level (three tracks) are the original's fresh-profile values
(owner decision 5). The track names come from the user's TRACKDAT.TXT at run time; tests use invented names.

## Design

- **Model** (`src/S1Select.*`, pure): the front end's state (`S1NameEntry`: the name, the position, the ring's letter
  and the camera's walk with one kept key; `S1TrackChoice`: the row, the current track, the slide's clock, the lit
  arrow, the gate) and the scenes (`S1NameRing`: the 26 cubes dropping in, the chosen letter's turn, the camera on the
  walk's chord; `S1TrackRow`: the maquettes turning, the camera on the slide). The front end owns the walk and the slide
  (its tests drive them with `tick`), the scenes follow them.
- **Scene** (`src/S1MenuScene.*`): one scene for the pages, the ring and the row: the letter cube, the six maquettes
  (every part of AMAPn, flat-coloured faces, unlit: the original's own colours), a camera anywhere
  (`S1MenuFrame::freeCamera`: position, pitch then yaw in the cubes' sense), the picture of the screen (MENU1H, MENU2H,
  MENU3H with their extensions, uploaded again when the screen changes: `Renderer::RefreshBackdrop`, at a black frame).
- **Front end** (`src/Frontend.*`): `ScreenId::S1Name`, `S1Track`; NORMAL GAME leaves the pages (MENU4, pull-back) for
  the ring; the ring's and row's keys and sounds as measured; ENTER on the ring keeps the name in the profile and opens
  the row on the last track raced; ENTER on an installed track opens NORMAL GAME's stand-in, the remaster's quick race
  setup with that track fixed (the car step of 4b; ESC there goes back to the row), with LAP NUMBER's laps and DIFF.'s
  file; on a track that is not installed it is refused (silent: no refusal sound could be measured) with the
  remaster's line TRACK NOT INSTALLED in the menu font under the row, blinking like NETWORK NOT FOUND, until the next
  key (`Frontend::S1RowTracks` and `S1TrackEnter` hold this default: easy to change). The row shows the profile's
  unlocked tracks (all six forward tracks are possible; MAP2-6 show maquette and name, ENTER refused while not
  installed). NEW TRACK AVAILABLE (MENU.TXT's line, `s1words::kNewTrack`) is the championship's (increment 8): only its
  word index is prepared.
- **Profile** (`src/S1Profile.*`): `name` (three letters A..Z, fresh GRA) and `tracks` (1..6, fresh 3), optional fields of
  format version 1 (older files: the fresh values).
- **2D layer** (`src/S1FrontView.*`): `BuildSelect`, the measured places; CPU previews `select2d_*`.

## Open points

- **Owner's call** (the brief's default, implemented): tracks that are unlocked but not installed (MAP2-6 today) stand
  in the row with maquette and name; ENTER on them is refused, silently (the original's refusal could not be measured:
  its row never reaches a locked track), with the remaster's line TRACK NOT INSTALLED in the menu font. One place
  (`Frontend::S1RowTracks`, `Frontend::S1TrackEnter`) to change it.
- The row's input gate is inferred, not measured: a press is taken once the 0.4 s arrow light is over (the slide 85 %
  done, the inventory's "mostly done"); the session's quick double press and hold landed on the car screen's first car.
- Near objects come out about 5-6 % larger than on the original (the chosen front cube on the ring: ink 58.9 rows
  against 55.8, its centre 5 rows lower), the far ring and the maquettes match. It fits the original projecting from an
  eye about 100-180 units behind its camera point, which would also explain increment 3a's 4 % wider page rows; it needs
  a measurement on a near object before the shared menu lens is changed (it is not changed here).
- The maquettes stay unlit, with their faces' own colours (the original's look, checked against DOSBox at the same
  turn): no added lighting or shadows yet (section 3 allows them; a later look pass).
- The arrows keep their places in the 4:3 frame on wide screens (beside the maquette, as composed); the picture
  extensions at 21:9 still wait for the owner (increment 0).
- NEW TRACK AVAILABLE (blinking when the championship opens a track): increment 8; only its word index is prepared.
- The car screen, the LOADnH picture and the race from it: increment 4b (the session also recorded the car screen's
  camera and objects: `dosbox/s2`, 77.5-87.0 s).

## Log

### 2026-12-04 00:15

- Worktree `wt/s1-front-inc4a` (detached at dd8f1c5) with junctions `game`, `third_party`, `work`.
- 00:23:12-00:23:45, DOSBox session 1 (`dosbox/measure_name_track.py`, a fresh copy, SDL disk audio): DOSBox never
  came to the front (another application was in front: this PC's foreground lock never expires, so a new window comes
  to the front only when the terminal that started it is in front). No key was sent, no screenshot taken; the script
  closed the session after 33 s. The fresh game copy was deleted. Session 2 waits (`dosbox/wait_and_run.py`, read-only
  polling of the foreground window's process and the input idle time, no focus call) until the terminal is in front
  and the owner has been idle for 15 s.

### 2026-12-04 00:44-00:46: DOSBox session 2 (`dosbox/s2`, 102.9 s)

- Started by `wait_and_run.py` at 00:44:34 when the terminal was in front and the owner idle; DOSBox came to the front
  by itself and stayed there for the whole key sequence (77 screenshots dropped while it was not yet in front at the
  start). A fresh copy (no CHOICE.DAT), the CD image read-only, SDL's disk audio driver (nothing to the speakers),
  DOSBox's own wave capture (Ctrl+F6 at 7.6 s, sent while in front).
- 38 keys after the capture key: the attract skip, NORMAL GAME, on the ring RIGHT, LEFT x 8 (past A), RIGHT, DOWN x 3,
  UP x 3, a double RIGHT 0.12 s apart, LEFT held 1.5 s, ESC, NORMAL GAME again, ENTER; on the row LEFT, RIGHT x 6, ENTER
  (which went on to the car screen: the row stops at the third track), on the car screen a double LEFT and a held LEFT,
  then ESC (car -> row), ESC (row -> ring), ESC (ring -> main page). The last ESC planned (quit to DOS) was not sent:
  the sequence had one screen more than planned; the script closed DOSBox 6 s after its last key.
- All 964 screenshots checked (contact sheets `analysis/s2_sheet_a.png`, `_b.png`): every one shows the DOSBox window
  only (its start-up screen, its DOS prompt, the game). None had to be deleted. The fresh game copy was deleted after the
  session.

### 2026-12-04 00:50-01:20: analysis, implementation, first checks

- Measurements and design above. Build `inc4a` (worktree), `test_s1_menu` 186 checks (115 + 71), the menu scripts against
  increment 3b's installed index: the new `s1_name_track.txt` 82 checks, s1_boot 42, s1_attract 37, s1_menu 89,
  s1_options 98 (96 + 2), selector 24, multiplayer 18, all passing; `test_s1_front_flow` 11 tests (10 + 1).
- GPU (development build, behind the gate, free each time; peaks 3025 MiB, 51 C, 56 W): `shots1`, `shots2` (the ring
  and the row at 4:3, 16:9, 21:9; the row at the spin phase of a DOSBox frame), `flow1` (the product flow through the
  menu session, 19 s with sound). The ring at rest matches DOSBox session 2's frame at 18.5 s (`analysis/cmp_name_s2_*`:
  title, name and dash within a pixel, the far letters on the original's, the front G 5 frame rows lower); the earlier
  `nav_02_name.png` was taken while the far cubes were still bouncing. The row matches the frame at 59.0 s at the same
  spin phase (`analysis/cmp_track_side.png`: the maquette's size, place and orientation).

### 2026-12-04 01:20-01:50: hints, tests, staging, regression 1

- The main page's hint for NORMAL GAME says what it opens now; the not-installed line takes the hint's place while lit.
- `tools/test_s1_front_flow.py`: a new test runs `s1_name_track.txt` on the synthetic pack; the CPU preview test counts
  the two new 2D layer previews per aspect (4 x 20 instead of 4 x 18: a deliberate change of an existing check).
- Final build `inc4a_final` (runtime 382ad432...). Isolated installation `stage_inc4a` (gen_v8b with this runtime): 165
  generated files installed byte-identical; the installed check lists the pack and the camera posts as before.
- `regress1` (`build_and_test_inc4a.py`, a copy of `work/main_verify/20261203/build_and_test_inc3b.py` with the worktree
  as REPO and s1_name_track.txt required on the installed index): native 328 / 41 / 107 / 50 / 186 / 62, all passing; 364
  Python tests, 0 failures, but 8 skipped: TSE_S1_CONTENT was given the generation folder instead of its `content`
  folder (the content tests of test_s1_attract and test_s1_sound skip without MAP1_cameras.json); run again (regress2).
  Menu scripts: the installed index passes selector 24, s1_boot 42, s1_attract 37, s1_menu 89, s1_options 98,
  s1_name_track 82, multiplayer 18; the development-content scripts fail with the baseline's counts (content_index 1,
  options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4, time_trial_s2 8, video_script 6, world_tour 12);
  the emulated development index passes all but the S1 scripts that need the pack (s1_attract, s1_boot, s1_menu,
  s1_options and the new s1_name_track).
- `regress2` (the same build, TSE_S1_CONTENT the generation's `content` folder): **PASS**. Native 328 / 41 / 107 / 50 /
  186 / 62; 364 Python tests (363 + the new flow test), 0 failures, 0 skipped; menu scripts as in regress1.
- Last source edits (`edit_final1.py`): the front end's row function renamed `S1RowTracks` (it shadowed the scene type);
  the stand-in setup's fixed TRACK row shows the user's name of the track. Final build `inc4a_final` again (runtime
  8d527aad...), isolated installation `stage_inc4a2` (165 files byte-identical, as before).

### 2026-12-04 01:50-02:35: final regression, races, GPU runs, video

- `regress3` (runtime 8d527aad5807f180bd03bdc3a7da6d45ad32b6b053fcf8c28fba80c242f9175 against `stage_inc4a2`'s installed
  index, sources unchanged during the run): **PASS**. Native test_classic_driving 328, test_frontend_pack 41,
  test_s1_intro 107, test_s1_attract 50, test_s1_menu 186 (115 + 71), test_s1_sound 62, all passing; 364 Python tests
  (363 + 1), 0 failures, 0 errors, 0 skipped. Menu scripts on the installed index: selector 24, s1_boot 42, s1_attract
  37, s1_menu 89, s1_options 98, s1_name_track 82, multiplayer 18, all passing; the development-content scripts at the
  baseline's counts (content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4,
  time_trial_s2 8, video_script 6, world_tour 12). Emulated development index: every script passes but s1_attract,
  s1_boot, s1_menu, s1_options and the new s1_name_track (they need the pack).
- Changed existing checks: `s1_boot.txt` (42, the count unchanged): NORMAL GAME opens the S1 NAME RING (was QUICK RACE),
  ESC goes back to the main page; its header. `s1_attract.txt` (37, unchanged count): the screen without the idle return
  is the name ring (was the quick race setup). `s1_options.txt` (96 -> 98): NORMAL GAME passes the name ring and the
  track row (two new screen checks, ENTER twice) before the quick race setup, three times; its header.
  `test_s1_front_flow.py`: the preview count 4 x 18 -> 4 x 20 and two file checks; a new test for s1_name_track.txt.
- Through the installed entry point of `stage_inc4a2` (`entry1`): selector 24, s1_boot 42, s1_attract 37, s1_menu 89,
  s1_options 98, s1_name_track 82, all passing.
- Races (`race1`, `race2`: `compare_race_inc4a.py`, dd8f1c5's runtime 463372ba... against this one, gen_v8b's MAP1, 75 s
  headless): byte-identical traces (the wall clock left out) and step logs for the classic race (trace 80b8afad...,
  steps d4415281..., the hashes of 3b's race4), with --difficulty normal, pro and rookie (PRO exits 1 on the known
  sim-only body check in both runtimes, identically), arcade driving and the default race (both on --autopilot: the test
  driver drives the classic model only; trace 006b8431...).
- GPU (behind the gate, free each time; staged runtime): `perf1`, 15 s of each screen in real time at 1920x1080: frame
  times avg 16.73 / 16.74 ms, p99 16.79 / 16.78 ms (the 60 per second cap holds; one 70-77 ms start-up frame), the GPU
  settling at about 23 W (peaks 2554 MiB, 46 C, 38 W). `video1`: the milestone video
  `docs/videos/20261204_012834_s1_front_inc4a_name_track.mp4` (1920x1080, 60 fps, 15.0 s, H.264 + AAC 48 kHz stereo;
  SHA256 c404adb4172328e7a2d703ea8c35da6ede2ccbee56ac479f8494442e64c0037c): the installed version's runtime with the
  launcher's arguments, from the sc checkout (the CD image's menu song). Its 15 s: MAIN after the intro skip, NORMAL GAME
  (MENU4) with the pull-back, the ring dropping in, the camera walking G -> A (silent), DOWN (MENU6), B C at the second
  position, DOWN (MENU6), D E: ACE, ENTER (silent), the track row, RIGHT twice (MENU7, the slide, the right arrow lit),
  ENTER on LINDBURG refused (silent, TRACK NOT INSTALLED), LEFT twice (MENU7), ENTER on PALM TOWN: the stand-in setup.
  `check_video_audio.py`: every scripted sound at its key (NCC 0.85-0.97, 2 ms), the silent keys at the menu song's
  0.21-0.34; peak 0.959, no full-scale sample; the MP4's audio 15.0 s, correlation 0.998 with the WAV's cut. Frames
  (`video1/frame_*.png`, `analysis/video1_sheet.png`) and `analysis/video_vs_dosbox.png` (six moments next to DOSBox
  session 2's frames of the same moments: the ring dropping in, the walk, the second position, the row, the slide with
  the lit arrow, LINDBURG): the ring, the walk, the name and dash, the maquettes, arrows and names match; the ring and the
  row read as an HD version of the original. Peaks 2915 MiB, 49 C, 56 W.
