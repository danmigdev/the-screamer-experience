# S1-072 increment 3a: the original Screamer 1 letter-cube menu scene (MAIN and OPTIONS)

Created 2026-12-03 20:30:25. Board card S1-072, first half of increment 3 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc3a` at `6de4065` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261203_inc3a/` (local only). Builds on increments 1
([plan](20261203_171833_s1_front_inc1_selector_intro.md)) and 2 ([plan](20261203_190423_s1_front_inc2_attract_cameras.md)).

Split of increment 3: **3a** (this plan) the menu scene path in the renderer, the MAIN and OPTIONS pages drawn and
animated like the original, the transitions between them and to and from the intro and the races. **3b** (later): the
menu sounds (M4), the options' effects on the game (laps, difficulty, DETAIL view distance, music on/off), VIEW RECORDS.

## Rules

- How the original looks and moves (cube positions and spacing, lens, ripple, fly-in, turns, camera pull-back and roll,
  logo speeds, fades, the NETWORK NOT FOUND blink) comes from measurements of the original running under DOSBox (guest
  memory reads and screenshots of the DOSBox window only) and from the user's own data files (ALETTER.3DX geometry,
  MENU.TXT, MENU.COL). Never from the original's code; OpenScreamer is not used for any value here. The implementation
  is this project's own design.
- Every word, picture, logo and letter texture is read from the user's local pack at run time; code, tests and fixtures
  carry none of them (synthetic fixtures).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`.
- DOSBox: at most two short sessions, keys only while DOSBox is already in front, never forcing focus; screenshots of the
  DOSBox window only while it is the foreground window.

## Measurements of the original (session 1, 2026-12-03 20:41, 137 s)

Evidence: `sc/work/agent_s1_front/20261203_inc3a/dosbox/` (local only): `measure_menu.py` (the session), `s1/` (guest
memory logs, the DOSBox DAC, 1375 screenshots of the DOSBox window, all taken while it was in front), `an*.py`,
`analysis/measured.json`. A fresh copy (no CHOICE.DAT): the boot attract skipped with ESC, then 56 keys through MAIN,
OPTIONS, NETWORK GAME, the name ring and CHAMPIONSHIP. DOSBox came to the front by itself; focus was never requested.

The menu's letter cubes are 160-byte records in guest memory (position x y z, three angles in 2048ths of a turn, a
letter); the camera is the engine's camera block (LE 0x1109A0: angles, position, matrix); the logos are the sprite list
(LE 0x11CB10). Original units: 256 per metre. The menu runs at 50 frames per second.

| What | Measured | Evidence |
|---|---|---|
| Camera | eye (0, 0, 4100) looking along -z; the race lens: focal 256 px of the 400 lines, axis at the frame's centre; the 640x400 frame on a 4:3 screen (pixels 1.2x as tall as wide) | camera block; rows on nav_01 within 3 px |
| Rows | y = -608 + 768 ((n - 1) / 2 - i): MAIN 928 .. -2144, OPTIONS 1312 .. -2528; letters x = 320 (L - 1) - 640 k (first letter at +x = left); the space is a cube too; cube 516 units | cube records |
| Faces | the chosen line rx 0 (bright face), the others rx 1024 = 180 degrees about x (dim face); rx > 0 turns the front face down | records, screenshots mid-turn |
| Line change | the old line 0 -> 1024 and the new 1024 -> 0 together, linear, 4100 units/s: 0.25 s | records 15.27-15.52 s |
| Value change | ENTER cycles (LEFT / RIGHT do nothing): the line turns 0 -> 512 (0.125 s), the word is swapped, then 512 -> 0 | records 61.49-61.84 s, screenshots |
| Ripple | z only, amplitude 150 units; other lines: period 0.670 s, phase + 1.086e-4 turn per x unit and + 1.198e-4 per y unit (a wave across the page); the chosen line: period 2.675 s, all its cubes in phase | sine fits of 54 cubes over 3 s, rms 2-8 units |
| Fly-in | two styles, alternating over the five page entries (behind, front, behind, front, behind). Behind: the page as one block, scale 1 - (1 - u)^1.45, centre z -4450 (1 - u)^1.4, xy spiralling in clockwise (about one turn, radius about 1000 -> 0), 0.935 s (two instances). Front: each line starts as an arc (spacing 381, turning 5.3 degrees per cube) 3100-4700 units aside and 1300-1650 in front, every cube going straight to its place with g = (1 - (u - 0.05) / 0.95)^1.75, 0.85-1.02 s (two instances) | records of all cubes, fits |
| Page switch | MAIN <-> OPTIONS <-> NEW/RESUME: the old cubes vanish at once, the new page flies in; no palette fade, the logos stay | DAC at 1.000 throughout |
| From outside | (intro skip, back from the name ring) black 0.47 s, then the 1.6 s linear fade-in with the fly-in, and the two logos slide in from the left at 700 (MENUH.SPR/15) and 1400 px/s (14), constant speed, both at rest 1.063 s after the page opens | DAC, sprite list, back buffer |
| Leaving to a game | (NORMAL GAME -> name ring) the camera pulls back z = 4100 + 19590 (1 - e^(-t/0.523)) and rolls at 180 degrees/s (the picture turns counter-clockwise) while the picture fades to black in 0.5 s | camera block, DAC 119.91-120.39 s |
| Idle return | the 0.5 s fade only, the camera stays (increment 2's recording re-read) | inc2 data object |
| NETWORK NOT FOUND | MENU.TXT's line in MENUH.FNT/0 at (171, 380), centred on x 320, ramp 2 of the page palette; blinks 0.79 s on / 0.50 s off (period 1.288 s) on a free-running clock until the next key | screenshots 44.7-51.9 s (6 cycles), matcher NCC 0.86 |
| OPTIONS | DETAIL (HI -> LOW -> MID), DIFF. (NORMAL -> PRO -> ROOKIE), LAP NUMBER (3 -> 5 -> 10 -> 25), SPEECH, MUSIC (ON <-> OFF), VIEW RECORDS; ENTER cycles with wrap-round; no wrap of the list; ESC -> MAIN on OPTIONS | screenshots after each key |
| Lists | MAIN and OPTIONS stop at both ends | DOWN at the last, UP at the first line |
| CHAMPIONSHIP | opens the NEW / RESUME page (MENU.TXT's NEW, RESUME), behind-style fly-in | screenshots 130.7-136.8 s |

## Design

- **Model** (`src/S1Menu.*`, pure, device-independent, like `S1Intro` and `S1Attract`): the measured layout, ripple, turns
  (a line change; a value change: a quarter turn, the word swapped, back), the two fly-in styles (alternating with the
  front end's count of page entries, so the alternation runs on across sessions), the page fade-in and the logos' slide
  from outside the pages, the pull-back and roll when leaving, NETWORK NOT FOUND's free-running blink. Each cube keeps a
  slot (line x 16 + letter) so its motion vectors follow it from frame to frame. Our one smoothing: the switch between
  the two ripple rhythms runs over the 0.25 s turn (the original jumps up to 300 units in one frame).
- **Scene kind** (`src/S1MenuScene.*`, `--s1-menu`): an `IScene` with the pack's letter cube (one part per character
  frame), one draw per cube slot (world and previous world: motion vectors), the original's camera; unlit (the textures'
  own colours: the bright and dim faces keep the original's contrast), no fog. Two small renderer additions, inert for
  every other scene: `CameraState::pixelAspect` (the projection widens the view by the 640x400 frame's 1.2 pixel aspect,
  so the rows have the original's proportions on screen; Hor+), and `IScene::Backdrop` (a screen-fixed picture in the
  sky's texture slot, drawn by the sky pass with no motion and sampled at the un-jittered position so DLSS gathers its
  detail: the MENU1H picture with its side extensions, composed at the HD scale). A fixed bloom threshold
  (`--bloom-threshold 0.7`) makes the white letters bloom; motion blur works from the cubes' motion vectors; every page
  that appears resets the DLSS/TAA history. The session runs with no ray tracing (the sun's shadows would darken the
  original colours), no vignette, at most 60 frames per second.
- **Front end** (`src/Frontend.*`): `ScreenId::S1Options` and `S1Champ`; no-wrap lists on every S1 page; LEFT / RIGHT do
  nothing; ENTER cycles OPTIONS values (kept in `s1_profile.json`, format version 1 with new optional fields: older files
  keep the defaults); CHAMPIONSHIP opens NEW / RESUME (the closest behaviour to the original: its items wait for
  increment 8); NETWORK GAME raises NETWORK NOT FOUND until the next input; NORMAL GAME and SPECIAL MODES start the 0.5 s
  leave (pull-back, fade) and then open the remaster's S1 quick race / time trial setup; ESC on OPTIONS / NEW-RESUME goes
  back to MAIN on the item, on MAIN to the selector (as increment 1). The S1 menu session's backdrop command is
  `--s1-menu --no-hud --no-rt --no-reflections --vignette 0 --bloom-threshold 0.7 --music-slot menu`; content whose pack
  cannot build the scene falls back to increment 1's flat page over the static scene.
- **2D layer** (`src/S1FrontView.*`): the two logos sliding in from the real left edge at their measured speeds (on screens
  wider than about 2.2:1 the first one arrives a little later, so that it still starts off-screen), the band's speed lines
  to the edges, NETWORK NOT FOUND, the remaster's hint line; CPU previews (`--s1-intro-preview`) at 4:3, 16:10, 16:9, 21:9.

## Steps

- [x] 1. Read the inventory, increments 1-2, the policy; worktree, junctions, output folder.
- [x] 2. DOSBox session 1: the menu's fly-in, ripple, line changes, OPTIONS, NETWORK GAME, leaving the pages.
- [x] 3. Analysis: the cube records and the camera in guest memory, the timings, the 2D layer.
- [x] 4. Pure menu-scene model (`src/S1Menu.*`), its headless test.
- [x] 5. Renderer: the screen backdrop (sky pass), the menu scene (`src/S1MenuScene.*`), frame cap.
- [x] 6. Front end: the S1 OPTIONS page, no-wrap lists, NETWORK NOT FOUND, CHAMPIONSHIP, profile options.
- [x] 7. Overlay: logos sliding in, NETWORK NOT FOUND; CPU previews at 4:3, 16:9, 16:10, 21:9.
- [x] 8. Tests: native, menu scripts, Python; build; full regression; staging.
- [x] 9. GPU: screenshots against DOSBox, the 15 s video.
- [x] 10. Inventory update, candidate.patch, files.txt, report.

## Open points

- The fly-in paths are models fitted to the measured instances (two of each style), not the original's exact paths; the
  starting points are pseudo-random per page entry (deterministic for tests). The alternation of the two styles held over
  five entries; whether the original alternates or draws them at random is not known.
- The switch between the two ripple rhythms is smoothed over the 0.25 s turn (the original jumps).
- On screens wider than about 2.2:1 the first logo arrives up to about 0.1 s after the band (it still starts off-screen).
- The 21:9 picture extensions still wait for the owner's acceptance (increment 0's open point).
- A direct `tse.exe --s1-menu` through the installed launcher gets the installed track added and runs a race (the
  launcher's direct-run rule); the product path (the menus) is unaffected. The standalone page is a developer view.
- Increment 3b: the menu sounds (M4), the options' effects on the races (laps, difficulty, DETAIL's view distance, music
  on / off) and VIEW RECORDS.


## Log

### 2026-12-03 20:30

- Worktree `wt/s1-front-inc3a` (detached at 6de4065) with junctions `game`, `third_party`, `work`.
- 20:41: DOSBox session 1 started (`work/agent_s1_front/20261203_inc3a/dosbox/measure_menu.py`): a fresh copy, muted,
  GDI output; guest-memory discovery of the pages that change once the menu runs, logged at about 30 Hz, the data object
  at 10 Hz, the DOSBox DAC at 60 Hz, screenshots of the DOSBox client area at 10 Hz while it was in front. DOSBox came to
  the front by itself and stayed there (0 frames dropped); no focus was requested. 137 s, 56 keys, closed by the script;
  the fresh game copy deleted after the analysis. One session was enough: the second was not used.

### 2026-12-03 20:45-21:10: analysis (results in "Measurements" above)

- The cube records were found in a small changing run of guest memory (160-byte records from 0x08FF60); their letter,
  position and angle fields were identified by the rows' spacing, the turn on each line change and the letters of the
  user's words. The camera, the sprite list and the clock are the data object's (as in increment 2). The game's back
  buffer (guest 0xDC60, 640 per row) gave the logos' positions; screenshots gave NETWORK NOT FOUND's blink and font.
- The first page entry's first 0.26 s were not logged (the discovery's own dumps); the other four entries were complete.

### 2026-12-03 21:10-22:10: implementation, CPU checks, first GPU checks

- Model, scene kind, renderer additions, front end, 2D layer, tests as in "Design". `tools/test_s1_menu.bat` 107 checks
  (model and profile), `tests/menu/s1_menu.txt` 89 checks; `s1_boot.txt` and `s1_attract.txt` updated (below).
- GPU (worktree build, behind the gate, free each time): the first frame of MAIN at 4:3 already matched nav_01's
  composition; the product flow recorded through the front end (`flow1`): MAIN fading in with the fly-in from behind and
  the logos, line changes, NETWORK NOT FOUND, OPTIONS flying in from the front, a value change, back to MAIN (behind), the
  pull-back and roll into the race setup. Shots at four aspects (`shots1`): the bright NORMAL GAME row spans x 97-539,
  y 127-149 of the 640x400 frame against 108-531, 130-152 on nav_01 (the chosen line's depth sway explains the 4 %);
  HI DETAIL 137-497 against 137-498.
- Frame cost (`perf1`, 1920x1080, DLAA, RTX desktop GPU): uncapped 1.08 ms per frame on average (median 0.99 ms: the
  GPU's whole frame is at most that); in the product session the cap holds 16.67 ms (p99 16.85 ms), the GPU 8 % busy at
  555 MHz, about 25 W.

### 2026-12-03 22:10-22:45: regression, staging, final GPU runs

- Regression `regress1` (`build_and_test_inc3a.py`, full build `inc3a_final`, runtime
  edeba10091a915cb35b751a9370f07799ade15e95e59ac0b1b23acd06fa3b0a3; sources unchanged during the run): native 311/311,
  41/41, 107/107, 50/50 and the new test_s1_menu 107/107; 353 Python tests (352 + the new S1 menu-pages flow test), 0
  failures, 0 skips (TSE_S1_CONTENT set: test_s1_attract ran its 5 content tests).
- Isolated installation `stage_inc3a` (gen_v7b with this runtime; no content change: 165 generated files installed
  byte-identical, the receipt content.json read by the installer as before). Menu scripts (`menus1`): installed index
  selector 24/24, s1_boot 42/42, s1_attract 37/37, s1_menu 89/89, multiplayer 18/18; the development-content scripts fail
  with the baseline's counts (content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4,
  time_trial_s2 8, video_script 6, world_tour 12); emulated development index: all pass but s1_boot, s1_attract and
  s1_menu (they need the pack); through the installed entry point selector, s1_boot, s1_attract and s1_menu pass.
- Changed checks: `s1_boot.txt` (41 -> 42): the S1 session's backdrop is `--s1-menu` instead of `--test-scene`;
  CHAMPIONSHIP, NETWORK GAME and OPTIONS are enabled (they react as the original's); DOWN from NORMAL GAME reaches
  CHAMPIONSHIP (no item is skipped); NORMAL GAME and SPECIAL MODES first leave the pages (`expect s1-leaving game`, a new
  check, then `tick 0.55`). `s1_attract.txt` (37): the focus after DOWN is CHAMPIONSHIP (was SPECIAL MODES, skipped
  items), and the quick race opens after the 0.5 s leave (`tick 0.55`).
- Final GPU runs from the isolated installation (behind the gate, free each time; peaks 3093 MiB, 55 C, 61 W):
  `gpu_shots` with the installed version's runtime binary (the launcher adds the installed track to direct runs, so the
  standalone `--s1-menu` pages ran on `versions/.../runtime/bin/tse.exe`, the same SHA): MAIN and OPTIONS at 4:3, 16:10,
  16:9, 21:9, `compare_*_side.png` / `_blend.png` / `_centre.png` against nav_01 and q1f_options_page (the same numbers as
  `shots1`); `gpu_video` through the installed `tse.exe --menu --menu-script`: the milestone video
  `docs/videos/20261203_213933_s1_front_inc3a_menu_scene.mp4` (1920x1080, 60 fps, 900 frames, 15.0 s): the skip's fade,
  MAIN fading in with the fly-in from behind and both logos, line changes (the cubes turning), OPTIONS flying in from the
  front, LOW DETAIL taking the place of HI DETAIL, DIFF. chosen, back to MAIN flying in from behind, two more line
  changes. Frames `gpu_video/frame_*.png`, `contact_sheet.png`, `zoom_turn_flyin.png`: the turns are crisp, the small
  block flying in from behind carries motion blur, no ghost or smear behind any page change.
