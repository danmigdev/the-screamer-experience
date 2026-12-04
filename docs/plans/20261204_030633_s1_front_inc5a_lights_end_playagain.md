# S1-072 increment 5a: the original Screamer 1 start lights, end screen, end camera and PLAY AGAIN?

Created 2026-12-04 03:06:33. Board card S1-072, first half of increment 5 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc5a` at `40d55c7` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261204_inc5a/` (local only). Builds on increment 4b
([plan](20261204_013717_s1_front_inc4b_car_loading_race.md)). Increment 5b follows: the record tables, BEST LAP as the
record to beat, VIEW RECORDS.

## Rules

- How the original's race start, race end and PLAY AGAIN? look, move and sound comes from measurements of the original
  running under DOSBox (guest-memory reads, the game's frame buffer, the DOSBox DAC, its own audio recording,
  screenshots of the DOSBox window only) and from the user's own data files read at run time. Never from the
  original's code. OpenScreamer (GPL-3.0) was read only as a behavioural reference, for what to look at; every value
  used here is measured.
- Every word and glyph is read from the user's local pack and content at run time (GAME.TXT, GAMEH.FNT, GAMEH.SPR,
  MAP1.COL, MAP1RPL.SPL through the local generation); code, tests and fixtures carry none of them (tests use invented
  data).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`, at
  most 4 threads, one heavy job at a time.
- DOSBox: at most two short sessions, started by the waiter (terminal in front, owner idle 15 s, no build of this
  agent running); keys only while DOSBox is already in front; screenshots of the DOSBox window only while it is in
  front; nothing to the speakers (SDL's disk driver); a fresh game copy, deleted afterwards.

## Steps

- [x] 1. Read the inventory, increment 4b, the attract cameras, the policy; worktree, junctions, output folder.
- [x] 2. Measurements from the existing captures (4b's session 3: the race start, ESC, PLAY AGAIN?, NO).
- [x] 3. DOSBox session 1 (TIME OVER, the end screen, the end camera, PLAY AGAIN? keys and blink, YES, a finished
      race with the follower, what follows, NO); analysis.
- [x] 4. Content: the race screen's font and start lights in the front-end pack (recipes Real-ESRGAN v9 / CPU v10).
- [x] 5. Pure models: the start lights, the end screen, PLAY AGAIN?, the end camera.
- [x] 6. Front end, race session, overlay, headless S1 race runner.
- [x] 7. Tests: native, menu scripts, headless races, Python; build; full regression; staging; race byte-identity
      (regressions 1-3 PASS; regression 3 after the policy fix of PLAY AGAIN?'s row fallbacks is the final one).
- [x] 8. GPU: screenshots against DOSBox, the 15 s video with sound.
- [x] 9. Inventory update, candidate.patch, files.txt, report.

## Measurements of the original

Sources (local only, `sc/work/agent_s1_front/20261204_inc5a/`): 4b's DOSBox session 3 (`20261204_inc4b/dosbox/s3`: the race
start, ESC in the race, PLAY AGAIN?, DOWN, ENTER on NO) re-read, and this increment's session 1 (`dosbox/s1`, 219.7 s,
below): race 1 out of time with nobody driving, its end screen with ENTER 2 s in, PLAY AGAIN? with DOWN and UP, YES; race 2
the same race again driven by S1-066's follower (keys like a player's, from read-only memory) for three laps to a finish,
its end screen, the replay that follows, ENTER and ESC in it, PLAY AGAIN? with DOWN, UP, ESC. The cameras, the player's
record and the clocks at about 60 Hz (LE 0x10F800..0x114400), the game's frame buffer at 10 Hz and 50 Hz in bursts, the
DAC, DOSBox's own wave capture, 2200 screenshots of the DOSBox window. Analysis scripts: `an/*.py`. Places and colours by
exact matching of the user's GAMEH.FNT and GAMEH.SPR glyphs in the displayed frames (palette indices; every ink pixel).

| What | Measured | Evidence |
|---|---|---|
| Start lights | GAMEH.SPR/0 (off) from the race's start (its clock is the fade-in's: the race's clock restarts there), /1 one red 2 s later, /2 two red at 4 s, /3 green at 6 s = GO (the checkpoint clock starts), gone at 8 s; at (240, 108) of the 640 x 400 frame, the sprite's own offset 0 | screenshots s3 (60.84 / 62.85 / 64.85 / 66.93 s: steps 2.01 / 2.00 / 2.08 s), frame buffers s1 (race 1 and race 2: sprite changes at clock 2.01 / 4.08 / 6.34 / 8.11 at 10 Hz), green with the checkpoint clock (clock 6.03 / 6.04) |
| Race over | finished (laps done = the LAP NUMBER) or out of time (the checkpoint clock at 0 with the car stopped: race 1 at clock 21.01 = GO + 15 s); the end screen from that frame | player record s1 |
| End screen | big font GAMEH.FNT/0 through ramp 2 of the race palette (indices 32..47), each line centred at x = 2 floor((320 - w / 2) / 2), glyphs one pixel right of their cells: TIME OVER (GAME.TXT 22) at y 180; finished: "&lt;ordinal&gt; POSITION" (GAME.TXT 1..10, 0) at y 180 and the total time mm:ss:hh at y 240 (race 2: 10TH POSITION 01:52:55, the HUD's TOTAL); every ink pixel exact. The HUD stays (lap, position, clocks, radar, instruments) | frame buffers s1 51.5, 49.3, 188.2-192.8 s; `an/e1_match.py` |
| End hold | the race runs on behind it (the AI, the clock); it stops 5.02 s after the race was over (both races: clock 21.01 -> 26.03, 123.891 -> 128.911); ENTER 2 s in: no effect, no sound | player record, clock, keys s1 |
| End camera | from the frame after the race is over: the replay post (RPL.SPL) nearest the car in plan (post 0 in both races), on the line from the car's road point to the post, 1500 units from the car (1501 measured: integers), looking at the car; it gets there by a fly-across from the race's chase camera, the offset left falling by 0.950 per 1/50 s frame (race 1: 2688 -> 2553 -> ... units; race 2: 0.947-0.953 with the car braking), no cut; it follows the car as it rolls to a stop. A change of post on the way was not seen | rendered camera LE 0x1109AC and the player's record s1, `an/e1_camera*.py` |
| After a finished race | 5.02 s, a 0.5 s fade-out, the replay fades in (increment 6); ENTER in the replay: nothing; ESC: PLAY AGAIN? over its picture. After out of time: PLAY AGAIN? straight after the end screen | DAC, clock, keys s1 |
| PLAY AGAIN? | the race stops on the frame of ESC (or the end screen's end); 0.33 s later the picture is the 3D view alone (no HUD, no end texts) darkened, with PLAY AGAIN? (GAME.TXT 19) at y 104 and YES / NO (20, 21) at y 184 / 244, centred as the end lines; the question and the chosen answer through ramp 2, the other answer through ramp 14 (the grey ramp 224..239); YES chosen at first | s3 and s1 frame buffers (0.326 / 0.333 s after the clock stopped), every ink pixel exact |
| Darkening | the colours of the scene x 0.4230 (least squares over 42 000 pixels, 522 colour pairs): 0.7506 per application of the radar's 75 % three times; all at once (the first darkened frame is final) | s3 frame buffer 71.92 -> 72.13 s, `an/pa_table.py` |
| Blink | the chosen answer dim 0.16 s, lit 0.16 s, ... (period 0.3196 s over 22 periods), dim first, on a free-running clock (a change of choice keeps the phase; DOWN: NO lit within the current lit half) | s1 frame buffers at 50 Hz, `an/e1_blink.py` |
| Keys | DOWN: NO; UP: YES (no wrap assumed: the ends were not pressed); ENTER: the chosen answer; ESC: NO (back to the menu); all silent (no MENU sample matched, NCC 0.15-0.21) | wave capture s1, s3 |
| Way out | ENTER / ESC: a linear 0.5 s fade of the DAC; YES: the same race starts 0.05 s after it (clock 0.02), fading in over 0.5 s with its lights, no LOADING; NO / ESC: black 0.5 s, the main page fades in (1.6 s) with MENU1 | DAC s3 75.6-77.0 s, s1 63.42-64.51 s and 212.94-215.5 s |
| Music | the race's CD song plays on through the end screen and PLAY AGAIN? and stops when the race is left (the CD audio is not faded under DOSBox); the engines' level falls after the finish | wave capture s1, s3 |

Not measured: GREAT! (first place was not reached: the follower finished 9th and 10th); its line is put one line pitch above
the position line (y 120, inferred). A change of the end camera's post while the car rolls (cut, inferred as the attract
cameras'). UP on YES and DOWN on NO. The engine sound's stop (the remaster has no race sound effects yet, R13: increment 9).

## Behavioural constants

The light steps, the end hold (5.02 s), the question's delay (0.33 s), the darkening (0.75, three times), the blink
(0.16 s), the end camera's reach (1500 units) and fly-across (0.95 per 1/50 s, the attract cameras'), the 0.5 s fades, and
every place above are the original programs' own behaviour, measured at run time (none of the user's data files holds
them). The words (GAME.TXT), the glyphs and the light sprites (GAMEH.FNT, GAMEH.SPR) and the replay posts (MAP1RPL.SPL) are
read from the user's files through the local generation; tests use invented data.

## Design

- **Content** (recipes Real-ESRGAN v9 / CPU v10, pinned by `pin_inc5a_recipes.py` in the output folder; v8 / CPU v9 and
  older byte-unchanged): `frontend_methods.race_screen = gameh` (`tools/s1_frontend.py --race-screen gameh`): GAMEH.FNT/0 (shades,
  scale4x like every font) and GAMEH.SPR/0-3 (the race palette MAP1.COL, the recipe's sprite method) of GFX/GAME.DAT join the
  front-end pack; the generation receipt lists the two members as sources. The installed content had no race-screen art at
  all (the developer HUD atlas `GAME_hud.*` is not part of the local generation, and font 0 is in no atlas).
- **Models** (`src/S1RaceEnd.*`, pure): `S1StartLight` (the sprite of the race's clock), `S1CentredX`, `S1RaceClockText`,
  `S1EndScreenLines` (from the GAME.TXT lines), `S1RaceEnd` (the end screen's 5.02 s), `S1PlayAgain` (the race stopped, the
  question after 0.33 s, YES / NO, the blink, ESC as NO, the 0.5 s way out, the darkening factor). `S1EndCamera`
  (`src/S1Attract.*`): the nearest replay post in plan, 1500 units from the car toward it, the fly-across from the race's
  camera, every later post change a cut. `S1RaceStart` gains the start without its picture (PLAY AGAIN?'s YES).
- **Front end** (`src/Frontend.*`): CAR SELECTION's launch passes `--countdown 6`; `ScreenId::S1PlayAgain`; in an S1 race
  (`S1Race()`: a launch with an original track number) ESC opens PLAY AGAIN? instead of the pause menu, main.cpp opens it
  at the end screen's end (`OpenS1PlayAgain`); its keys as measured; at the fade's end YES launches the same race with
  `--s1-race-again`, NO goes back to the S1 main page. The remaster's results screen, RESTART and pause menu are not used
  by the S1 race; the remaster's races keep them.
- **Race session** (`src/main.cpp`): `S1RaceFlow` (shared with the headless check): the race over -> the end screen's clock,
  the end camera from the next frame (its cuts reset the DLSS/TAA history and the motion blur), the question due. Overlay
  (`src/S1FrontView.*`): the lights (unless the developer HUD art draws them), the end lines, PLAY AGAIN? (three black
  quads of alpha 0.25 over the whole screen after tone mapping, the texts); the HUD's countdown digits and GO! left out;
  the race's song plays on (no crossfade at the finish, no pause under the question); the way out's fade of picture and
  music; no loading screen between the race and the next session. `--s1-race-again`: black until the race is ready, then
  its fade-in.
- **Headless** (`--s1-race-start N --sim-only S`, `--s1-race-keys`, `--s1-race-log`): the race and its flow without window
  or GPU, a front end in race mode for PLAY AGAIN?, the measured rules checked (lights, clock stopped, end lines and hold,
  end camera, question delay, way out, YES and NO).
- **Hooks**: the records (5b) and the replay (6) come between the end screen's end and the question (main.cpp, where
  `S1RaceFlow::Step` reports it due).

## Open points

- **GREAT!'s place** (first place only) is inferred (y 120, one line pitch above the position line): the original was not
  won under DOSBox. A session that wins a race would measure it (the remaster's autopilot wins from the back of the grid, so
  the line is seen in the video).
- **YES reloads the race**: the remaster starts a new race session (the scene and its HD content loaded again) and stays
  black meanwhile (0.5 s in the fixed-step recording; in real time until the race's first frames are steady), where the
  original restarts 0.05 s after its fade. An in-place restart of the race (every car, the
  clocks, the damage, the effects) would remove the wait; not attempted here (risk to the race's determinism).
- **The end camera's post change** while the car rolls on is a cut (inferred from the attract cameras); the original's
  cars stopped near one post in both measured races. The switch to the end camera itself is the measured fly-across (no
  cut, so no history reset there), where the brief expected a cut with a reset.
- **The darkening** is measured all at once (the first darkened frame is final, 0.75 three times); the inventory's "three
  steps" are the three applications, not three frames.
- **ESC during the end screen** opens PLAY AGAIN? at once (as ESC in the race); not measured on the original (ENTER there
  was, and is ignored).
- **After a finished race** the original fades out (0.5 s) into the replay and asks PLAY AGAIN? on ESC in it; until the
  replay (increment 6) the question follows the end screen directly, as after TIME OVER.
- **The engine sound's stop and the win / lose / no-time voices** (E1) and THREE / TWO / ONE at the lights: the remaster has
  no race sounds yet (R13, R14: increment 9). The CD song is kept through the end screen and the question (measured).
- **The total time** is the remaster's race clock from GO (its HUD's TOTAL), where the original's HUD and end screen count
  from the first start-line crossing (about 5.2 s after GO on MAP1): a difference of the classic race's HUD, not of this
  screen.
- The records (5b) and the replay (6) have their hook between the end screen's end and the question (main.cpp).
- **The remaster's HUD after the finish**: its POSITION follows the live order and its TOTAL keeps counting while the
  end screen is up (seen in the video); the original's HUD showed the finish position (no car was behind to check a
  change) and the TOTAL from its own start. A HUD matter (the classic HUD's rows), not of the end screen.
- The installed product's race HUD is still the remaster's (the developer HUD atlas `GAME_hud.*` is not part of the local
  generation); the start lights and the end screen come from the pack and suit both HUDs.

## Log

### 2026-12-04 03:06

- Worktree `wt/s1-front-inc5a` (detached at 40d55c7) with junctions `game`, `third_party`, `work`.
- 4b's session 3 re-read (`an/*.py`): the start lights against the race's fade-in, ESC's PLAY AGAIN?, its darkening,
  layout, colours, blink, keys, sounds, the fade-out after NO.
- The installed content (gen_v8b) has no race-screen art: `GAME_hud.*` (the developer HUD atlas) is not part of the
  local generation, and GAMEH.FNT's big font 0 (the end texts, PLAY AGAIN?) is in no atlas at all. Content change
  needed (step 4).
- 03:20: DOSBox session 1 started by the waiter (`dosbox/measure_end.py`).

### 2026-12-04 03:20-03:24: DOSBox session 1 (`dosbox/s1`, 219.7 s)

- Started by the waiter (`dosbox/wait_and_run.py`, 4b's rules: the terminal in front, the owner idle 15 s, no build of
  this agent running) at 03:20:55; DOSBox came to the front by itself and stayed there for the whole session (no key
  skipped, no screenshot dropped). A fresh copy (no CHOICE.DAT), the CD image read-only, SDL's disk audio driver,
  DOSBox's own wave capture (Ctrl+F6 at 7.4 s, sent while in front).
- Keys: the attract skip, NORMAL GAME, ENTER on the name ring, the first track, the first car (the Shadow automatic);
  race 1 with no key until out of time, ENTER 2 s into the end screen; PLAY AGAIN?: DOWN, UP, ENTER (YES); race 2: the
  follower (Accelerate and Left / Right by the heading error, 492 key events, only while DOSBox was in front) for three
  laps (10th, 01:52:55); after the end screen the replay: ENTER (nothing), ESC (PLAY AGAIN?); DOWN, UP, ESC (the menu);
  ESC (quit to DOS). The script closed DOSBox after it.
- All 2200 screenshots checked on contact sheets: every one shows the DOSBox window only. None had to be deleted.

### 2026-12-04 03:25-03:50: analysis, content, implementation

- Measurements above (`an/e1_*.py`, `an/s3_*.py`, `an/pa_*.py`).
- Content: `--race-screen gameh` in `tools/s1_frontend.py`, the method key in `tools/s1_generate.py`, recipes v9 / CPU v10
  (`pin_inc5a_recipes.py`: v9 d8a96e33..., CPU v10 304bb96e...; v8 e5f89d48... and CPU v9 5cd98cdd... unchanged).
  `gen_v9` (Real-ESRGAN v9 behind the GPU gate, free at once, 232.5 s, receipt a76dde1b...): PASS; against gen_v8b 162 of
  164 payload files byte-identical, the two others exactly `frontend/S1FE_atlas.png` and `frontend/S1_frontend.json` (its
  atlas size, methods (+ race_screen), sprites (+ GAMEH.SPR/0-3), fonts (+ GAMEH.FNT/0) and the atlas's hash; the old
  sprites and fonts unchanged but their atlas rectangles); the receipt adds `GAME/GAMEH.FNT` and `GAME/GAMEH.SPR` as
  sources; no file added or missing; the 51 originals unchanged. `gen_v10cpu` (CPU v10, 166.0 s, no GPU): PASS, 139 of 164
  identical to gen_v8b, the others the upscaled files and the manifest.
- Code as in "Design". Python content tests (`test_s1_frontend`, `test_s1_generate`, `test_s1_upscaler`, `test_s1_cameras`):
  82 tests pass.
- Builds `inc5a`; native `test_s1_menu` 287 (238 + 49), `test_s1_attract` 67 (50 + 17); headless races (`races1`,
  `races2`: `race_end_runs.py`, gen_v9): out of time + YES, ESC + DOWN + ENTER, ESC + ESC, finished first alone (GREAT!
  1ST POSITION 00:41:03), finished 3rd from the back of the grid + YES, the again start + ESC + NO: all PASS; the new
  `tools/test_s1_race_end.py` 6 tests; the menu scripts on the staged index (`stage_inc5a`, gen_v9 + this runtime): the new
  `s1_race_end.txt` 68, `s1_car_loading` 76, `s1_name_track` 81, `s1_options` 96, all passing; `test_s1_front_flow` 13
  tests (12 + 1).

### 2026-12-04 03:55-04:05: GPU check (`check1`, behind the gate, free at once)

- The product path recorded (`check_flow.txt`, 2760 frames at 1920x1080): SCREAMER, the intro skipped, NORMAL GAME, the
  first car, LOADING, the lights (off, one red, two red, green at their places), out of time, TIME OVER in the big font
  with the end camera flying from the chase view over the car to the front view of post 0, PLAY AGAIN? darkened with the
  blinking choice, NO, YES, the fade, black, the same race fading in with its lights (no LOADING), ESC during the lights,
  PLAY AGAIN?, NO, the fade, the S1 main page (`check1/sheet.png`).
- Found: the remaster's own TIME OVER / FINISHED banner (`DrawRaceHud`) under the original's end screen: left out in the S1
  race when the pack has the race-screen art (`endBanners`; the remaster's races keep it).
- Side by side with the DOSBox frames (`analysis/check1_vs_dosbox.png`): the lights' places and steps, TIME OVER's place, the
  end camera's framing at post 0 (the car from the front, the same composition), PLAY AGAIN?'s places and darkening, the
  race again fading in with its lights off.

### 2026-12-04 04:00-04:10: regression 1

- `regress1` (`build_and_test_inc5a.py`: the main template with the worktree as REPO, BUILD_NAME inc5a_final, the new
  `test_s1_race_end` module and `s1_race_end.txt` required on the installed index; installed index `stage_inc5a`, content
  gen_v9), runtime 140d070b...: **PASS**. Native test_classic_driving 328, test_frontend_pack 41, test_s1_intro 107,
  test_s1_attract 67 (50 + 17), test_s1_menu 287 (238 + 49), test_s1_sound 62; Python 374 (365 + 9), 0 failures, 0 skipped.
  Installed index: selector 24, s1_boot 42, s1_attract 37, s1_menu 89, s1_options 96, s1_name_track 81, s1_car_loading 76,
  s1_race_end 68 (new), multiplayer 18, all passing; the development-content scripts at the baseline's counts. Emulated
  development index: every script passes but the seven that need the pack.
- After it: ESC under the LOADING picture (or YES's black start) would have opened the question under the picture; ESC now
  waits until the race runs (window and headless).

### 2026-12-04 04:04-04:10: regression 2 (final), staging

- `regress2` (the same, after the ESC change), runtime **13efb3db397f91bba14e9a2e39dfbd113c848392247cd6b65376dc88f6dd8cd3**:
  **PASS**, the same counts as regression 1 (native 328 / 41 / 107 / 67 / 287 / 62; Python 374, 0 failures, 0 skipped;
  installed index: every S1 script, selector and multiplayer passing, s1_race_end 68; the development-content scripts
  at the baseline's counts: content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4,
  time_trial_s2 8, video_script 6, world_tour 12; development index: all passing but the seven pack-requiring S1
  scripts, s1_race_end the seventh).
- The headless races (`races2`): the end camera's fly-across 0.9582 per 1/60 s (0.95 per 1/50 s), its last distance to
  the car 5.86 m (1500 units); `finish_first` (the car rolls on past a post) 1 cut and 1 history reset.
- `stage_inc5a2`: this runtime with gen_v9 in an isolated installation in the output folder: PASS (165 content files
  identical to the generation; the front-end pack's check 36 sprites, 6 fonts).
- Command-line races (`racecmp1`, `compare_race_inc5a.py`, 40d55c7's runtime 2191fe0d... against 13efb3db..., gen_v8b
  content, 75 s each): classic, classic normal, classic pro (exit 1 in both: the known body check), classic rookie,
  arcade, default: trace.csv and the test driver's step log **byte-identical** in every run.
- 04:08: the milestone recording (`video1`, behind the GPU gate, free at once; the staged runtime and index,
  `video_flow.txt`, 8700 frames).
- Policy review of the patch: PLAY AGAIN?'s rows (the front end's own list, not drawn in the S1 race) fell back to two
  words of the original's text without the pack; now neutral stand-ins as `S1Word`'s ("ITEM n"). Regression 3 follows.

### 2026-12-04 04:09-04:22: the milestone video

- `video1` (541 s, exit 0; the staged runtime 13efb3db... and index; `video_flow.txt`: SCREAMER, the intro skipped,
  NORMAL GAME, the name ring, the first track, the first car with the autopilot driving, YES at 135.5 s): LOADING, the
  lights (off from the fade-in, one red at 10.3 s, two red at 12.3 s, green at 14.3 s, gone at 16.3 s), three laps, the
  finish in first place at about 128.0 s (GREAT! / 1ST POSITION / 01:53:78), the end camera flying from the chase view
  over the car to post 0, PLAY AGAIN? at 133.45 s, the blink, YES, the 0.5 s fade of picture and music, 0.5 s of black,
  the same race fading in with its lights and no LOADING (`video1/sheet.png`).
- **`sc/docs/videos/20261204_040907_s1_front_inc5a_lights_end_playagain.mp4`** (`cut_video.py`: 9.8-14.8, 127.7-131.2,
  133.1-136.0, 136.0-139.6 s of the recording, picture and sound cut together; H.264 1920x1080 60 fps, AAC 48 kHz stereo,
  15.0 s, 15.3 MB): 0-5 s the lights (off, one red at 0.5 s, two red at 2.5 s, green at 4.5 s); 5-8.5 s the finish, GREAT!
  1ST POSITION 01:53:78 over the HUD, the end camera's fly-across to the front view at the post; 8.5-11.4 s the end
  screen's last moment, PLAY AGAIN? over the darkened picture with YES blinking and NO dim, ENTER on YES at 10.9 s and the
  fade; 11.4-15 s black, the same race fading in without LOADING, its lights off then one red at 14.0 s. Frames every 0.5
  s inspected (`video1/video_sheet.png`). Sound: the race's song at about -20 dBFS throughout, fading with YES (-31 dBFS at
  11.0 s), silent in the black (11.5 s), the new race's song from 12.0 s; peak 0.63, no full-scale sample.
- Side by side with the DOSBox frames (`analysis/video_vs_dosbox.png`): the lights' places and states, the end screen's
  three lines (the original's 10TH POSITION / 01:52:55 at the same places, GREAT! above in ours), the end camera's
  composition at the post, PLAY AGAIN?'s places, colours and darkening, the race again fading in with the lights off.
  Visible differences, both of the remaster's HUD rather than of these screens: after the finish its POSITION follows
  the live order (2 once an opponent passes the stopped car; the original kept 10, nobody was behind) and its TOTAL keeps
  counting.

### 2026-12-04 04:20-04:30: regression 3 (final), races, staging, patch

- `regress3` (the final source: the rows' neutral fallback), runtime
  **8f5235e7abb5efcee0982b5805fa198d0c3add8cb6dcd5d16dc2474e914219ba**: **PASS** with exactly regression 2's counts (native
  328 / 41 / 107 / 67 / 287 / 62; Python 374, 0 failures, 0 skipped; installed index: every S1 script, selector and
  multiplayer passing, the development-content scripts at the baseline's counts; development index: all passing but the
  seven pack-requiring S1 scripts).
- `racecmp2` (40d55c7 against 8f5235e7...): classic, classic normal, classic pro (exit 1 in both), classic rookie,
  arcade, default: trace and step log byte-identical.
- `stage_inc5a3`: the final runtime with gen_v9 in a fresh isolated installation: PASS (165 content files identical).
- The milestone video was recorded with 13efb3db... (regression 2); the final runtime differs from it only in the rows'
  fallback words, which are not drawn and not used when the pack has GAME.TXT (as in the video).
- `candidate.patch` and `files.txt` written (base 40d55c7).
