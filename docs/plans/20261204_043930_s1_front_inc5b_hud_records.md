# S1-072 increment 5b: the original Screamer 1 race HUD, the race clocks, the records, BEST LAP and VIEW RECORDS

Created 2026-12-04 04:39:30. Board card S1-072, second half of increment 5 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc5b` at `643efbe` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261204_inc5b/` (local only). Builds on increment 5a
([plan](20261204_030633_s1_front_inc5a_lights_end_playagain.md)).

## Rules

- How the original's race HUD, clocks, records and VIEW RECORDS look, move and sound comes from measurements of the
  original running under DOSBox (guest-memory reads, its frame buffer, the DOSBox DAC, its own audio recording,
  screenshots of the DOSBox window only) and from the user's own data files read at run time. Never from the
  original's code. OpenScreamer (GPL-3.0) was read only as a behavioural reference, for what to look at; every value
  used here is measured.
- Every word, glyph and picture is read from the user's local pack and content at run time (MENU.TXT, GAME.TXT,
  GAMEH.FNT, IMPLET_H, IMPRES_H, MENUH.FNT, LOADnH through the local generation); code, tests and fixtures carry none of
  them (tests use invented data).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`, at
  most 4 threads, one heavy job at a time.
- DOSBox: at most two short sessions, started by the waiter (terminal in front, owner idle 15 s, no build of this
  agent running); keys only while DOSBox is already in front; screenshots of the DOSBox window only while it is in
  front; nothing to the speakers (SDL's disk driver); a fresh game copy, deleted afterwards.

## Steps

- [x] 1. Read the inventory, increment 5a, the HUD tool, the generation, the policy; worktree, junctions, output folder.
- [x] 2. Measurements from the existing captures (5a's session 1: the race HUD's clocks, TOTAL's start, the HUD after the
      finish, the record tables in guest memory; 3b's VIEW RECORDS screenshots).
- [x] 3. DOSBox session 1 (VIEW RECORDS fresh, two finished races and PLAY AGAIN? restarts for BEST LAP, VIEW RECORDS
      with the entries); analysis.
- [x] 4. Content: GAME_hud through the pinned recipes (Real-ESRGAN v10 / CPU v11), installer, content index.
- [x] 5. Pure models: the S1 race clocks, the record tables, the lap to beat, VIEW RECORDS.
- [x] 6. Front end, race session, overlay, headless S1 race runner.
- [x] 7. Tests; build; full regression; staging; race byte-identity.
- [x] 8. GPU: screenshots against DOSBox, the 15 s video with sound.
- [x] 9. Inventory update, candidate.patch, files.txt, report.

## Measurements of the original

Sources (local only, `sc/work/agent_s1_front/20261204_inc5b/`): increment 5a's session 1 re-read (`an/clocks*.py`,
`an/instr*.py`, `an/endcam_offsets.py`, `an/records_mem.py`), this increment's DOSBox sessions 1 and 2 (`dosbox/s1`, `dosbox/s2`;
`an/s1_*.py`, `an/s2_*.py`, `an/rec_*.py`) and 3b's VIEW RECORDS sounds (`20261203_inc3b/dosbox/analysis/sounds.json`). Texts
and places by exact matching of the user's GAMEH.FNT / MENUH.FNT glyphs (index = ramp x 16 + shade) in the displayed frames.

| What | Measured | Evidence |
|---|---|---|
| HUD places (4:3 frame) | every text of the race screen matched exactly (score 1.00) at the overlay's places: LAP n (face 1 ramp 5) at (16, 22) and N (face 4) after it at y 40, POSITION (1/5) at (552, 22), the checkpoint clock (6/2) centred at y 32, TOTAL / LAP TIME / BEST LAP (3/2) at x 16, y 112 / 144 / 176, km/h (2/7) fixed pitch at (542, 374), gear (2/1) at (608, 374) | 5a s1 frame buffers, `an/clocks3.py` |
| TOTAL, LAP TIME | 00:00:00 on the grid; both start at the car's first crossing of the line (5a race 2: game clock 11.34 = 5.34 s after GO; this session's races 11.37-11.43), the same frame as the checkpoint clock's first refill; LAP TIME starts again at each lap's line | 5a s1, s1 / s2 player record and frames |
| Laps | counted at the line (laps done +1 at each crossing after the first); LAP n shows done + 1, at most N | player record, frames |
| BEST LAP clock | the track's lap record (fresh 03:00:00), replaced at once by every faster lap of the race (5a race 2: 03:00:00 -> 00:42:12 -> 00:33:26; s2 race A 03:00:00 -> 00:38:00 -> 00:34:48) | frames |
| After PLAY AGAIN?'s YES | the next race's BEST LAP is the last race's best lap: race B (after A, 34.48) showed 00:34:48; race C (after B, finished, best 37.48, slower than the record 34.48) showed **00:37:48** | s2 frames 323.0 s, guest memory |
| After the finish | TOTAL stops at the total (01:52:55), LAP TIME shows 00:00:00 (restarted at the line, stopped), LAP 3/3, POSITION and the checkpoint clock stop; BEST LAP stays | 5a s1 frames 188-193 s |
| Out of time | TOTAL and LAP TIME stop when the car has stopped (s1 race B: 53.08 at game clock 64.5) | s1 player record |
| Instruments after the race | the rev counter, km/h and gear vanish on the frame the end camera arrives at its place (it jumped there from 3.5 / 4.3 units left: race 1 2.06 s, race 2 1.28 s after the end); the rest of the HUD stays | 5a s1 frames + camera, `an/instr3.py`, `an/endcam_offsets.py` |
| Record tables | six tracks x five laps (180 s) and five totals (900 s) under GRA on a fresh copy; a finished race enters at PLAY AGAIN?'s answer (not at the finish nor when the question comes): best lap always, total (3 laps) with its replay's number (shown as "R"); entries take the profile's name (HRA: the name ring turned once) | s1 / s2 guest snapshots, `an/s*_tables.py` |
| VIEW RECORDS list | a letter-cube page of the six track names (MENU.TXT's six), all six whatever the unlock level; opens on the first; ENTER: MENU4, the pages leave (pull-back, 0.5 s fade-out), the track's screen fades in over 0.5 s | s1 DAC and camera, `an/rec_fades.py`, 3b sounds |
| Records screen | the track's LOADnH picture; the box (96, 72)-(548, 392) darkened x 0.553 (least squares over 46 345 pixels: two applications of the 0.75 table, 0.7435 each); the track's name MENUH.FNT face 3 ramp 0 at y 4; BEST TOTAL TIME and BEST LAP TIME face 0 ramp 0 at y 80 and 240; rows face 1 fixed pitch (cell 18), 17 cells "n. NAM mm.ss.hh R" from x 166 (all centred by the race screen's rule, glyphs one unit right of their cells), y 120 + 20 k and 280 + 20 k, ramp 0, the chosen total ramp 1; LOAD2H for LAKE VALLEY | s1 / s2 frames 40.0, 54.5, 370.0, `an/rec_layout.py` |
| Records keys | the chosen total starts on row 1; UP / DOWN move it (MENU5), no wrap, silent at the ends; ENTER on a row without R: nothing; ENTER on a row with R: its replay (the race again with its lights and a blinking R: increment 6); ESC: black at once, the list fades in from outside (1.6 s) with MENU1 | s1 / s2 frames, DAC, 3b sounds |

Not measured: ties between equal times (a new time is put above an equal one: the remaster's choice); the sound of ENTER on a
row without "R" (the screen does not change); what ESC does inside a replay started from VIEW RECORDS (increment 6).

## Behavioural constants

The first crossing's rule (the checkpoint clock's first entry into marker 0), the HUD's stop at the race's end, the end
camera's arrival (4 units, `s1end::kArrive`), the fresh tables (180 s, 900 s, the fresh name), the 3-lap total rule, the entry at
PLAY AGAIN?'s answer, the next race's BEST LAP, the records screen's box, darkening (0.75 twice), fonts, places, pitch, ramps,
fade-in (0.5 s) and keys are the original programs' behaviour, measured at run time (none of the user's data files holds them).
The words (MENU.TXT's track names and headings), the glyphs (MENUH.FNT, GAMEH.FNT), the HUD art (IMPLET_H, IMPRES_H, GAMEH.SPR
4-5), the radar walls (MAP1.MMP) and the pictures (LOADnH) are read from the user's files through the local generation; tests use
invented data.

## Design

- **Content** (recipes Real-ESRGAN v10 / CPU v11, pinned by `pin_inc5b_recipes.py`; v9 / CPU v10 and older byte-unchanged): a
  seventh stage `hud` runs `tools/hud_assets.py` (rewritten as a pinned stage; its developer form is `--nearest` only, no
  Upscayl path): `GAME_hud.png` / `.bin` / `.json` next to the track. One source per element: the HUD art holds no start lights
  (`spr_0-3`) and no big font; those stay the front-end pack's. The installer validates the table as the engine reads it and the
  installed index lists it (`hud`); `ContentIndex::HudFor`.
- **Models** (`src/S1Records.*`, pure): `S1RaceClocks` (first crossing, laps at the line, the lap to beat, the stop at the race's
  end), `S1TrackRecords` (5 + 5 rows, fresh rows, entry above the first row not faster), `S1EnterResult`, `S1NextLapToBeat`,
  `S1RecordTimeText`, `S1RecordLine` (17 cells), the records screen's layout (`s1recview`). `S1Profile` keeps the six tables
  (written only when not fresh).
- **Race** (`src/Race.*`): with `RaceOptions::s1Clocks` (main.cpp sets it with `--s1-race-start`) the laps of the classic race
  are counted at the line by the checkpoint clock's crossings at the fixed step's race time; `S1Hud` gives the HUD its values;
  `S1Result` the race's result; `--s1-best-lap S` the BEST LAP clock's start. Command-line races are untouched.
- **HUD** (`src/Overlay.*`): `Hud::instruments` (the end camera arrived: none), `Hud::lights` (the pack's lights in an S1 race),
  `CarTelemetry::clock` (the needle's easing keeps the running clock). The remaster's own races with the generated art keep their
  countdown digits (the art has no lights).
- **Front end** (`src/Frontend.*`, `src/S1FrontView.*`, main.cpp): `ScreenId::S1RecordsList` (a letter-cube page) and
  `S1Records` (the menu scene's screen 5 with the track's LOADnH, the overlay's box and texts); PLAY AGAIN?'s answer enters the
  result (`EnterS1Result`) and YES passes `--s1-best-lap`; CAR SELECTION's race passes the track's record. Hooks: each total row
  has its replay number (increment 6 sets it; ENTER on a row with one logs the hook).
- **Headless** (`--s1-race-start`): the clocks checked every frame (TOTAL zero before the first crossing, then the time since it,
  never down for BEST LAP, everything stopped at the end, the end screen's time the HUD's TOTAL, YES's `--s1-best-lap`).

## Open points

- The replay and its "R" (increment 6): every total row carries its replay number (0 today); ENTER on a row with one only logs.
- A new time equal to an existing one goes above it (the original's tie order could not be measured).
- POSITION stays the finishing place through the end screen (measured in three races finishing 6th-8th; whether a car passed
  the stopped player in those 5 s is not certain).
- The S1 races use the shared HUD setting: by default the original art with the remaster's slight 3D; `flat` is the exact
  original look (owner decision: force flat in the S1 races?).
- The remaster's own races on the installed content now show the original HUD art too (the shared setting's default); they keep
  their countdown digits and banners.

## Log

### 2026-12-04 04:33

- Worktree `wt/s1-front-inc5b` (detached at 643efbe) with junctions `game`, `third_party`, `work`.

### 2026-12-04 04:47-04:55: DOSBox session 1 (`dosbox/s1`, 443 s)

- Started by the waiter (`dosbox/wait_and_run.py`: the terminal in front, the owner idle 4969 s, no build running) at
  04:47:26; DOSBox came to the front by itself. A fresh copy (no CHOICE.DAT), the CD image read-only, SDL's disk audio driver,
  DOSBox's own wave capture. 1322 key events, none skipped; 4416 screenshots of the DOSBox window, 1 dropped (not in front).
- Keys: the attract skip, OPTIONS, DIFF. ROOKIE, VIEW RECORDS (the list, PALM TOWN's records: 5 x DOWN, 5 x UP, ENTER, ESC;
  LAKE VALLEY's), back to MAIN, NORMAL GAME with the name turned once (HRA), race A (the follower, three laps, finished), its
  replay, ESC, PLAY AGAIN? YES, race B under a speed cap (6000 units/s was 84 km/h: out of time before the first lap).
  The script then stopped (its wait for race B's laps timed out) and closed DOSBox. The record-block thread failed to
  start (its folder did not exist yet): the guest snapshots stand in.

### 2026-12-04 04:57-05:04: DOSBox session 2 (`dosbox/s2`, 395 s)

- The same waiter (`wait_and_run2.py`, `measure_records2.py`): DOSBox in front by itself; 2354 key events, none skipped; no
  screenshot dropped. DIFF. ROOKIE, NORMAL GAME (HRA), race A (finished, 108.13, best 34.48), replay, ESC, YES, race B under
  a 14 500 units/s cap (finished, 117.29, best 37.48), replay, ESC, YES, race C (BEST LAP at its lights, ESC), NO, VIEW
  RECORDS (PALM TOWN: the entries and their R; DOWN, UP; ENTER on row 1: its replay), ESC; the script closed DOSBox.

### 2026-12-04 05:05-05:45: analysis, content, implementation

- Measurements above (both sessions; every screenshot of both checked on contact sheets `analysis/sheet_s*.png`: the DOSBox
  window only, none deleted). The two game copies were deleted after the analysis.
- Code as in "Design". Builds `inc5b`; native `test_s1_menu` 339 (287 + 52), `test_s1_attract` 67. Headless S1 races
  (gen_v9 content): from the pole the first crossing at race clock 1.34 s; from the back of the grid at 5.24 s (the original
  5.34 s), three laps at the line, BEST LAP 180 -> 35.44 s, the HUD's TOTAL 01:49:74 = the end screen's [PASS].
- Content: `pin_inc5b_recipes.py` (v10 / CPU v11 from v9 / CPU v10, which stay byte-unchanged); `gen_v11cpu` and `gen_v10`
  (Real-ESRGAN behind the GPU gate, free at once) both PASS: against 5a's gen_v10cpu / gen_v9, 164 of 164 payload files
  byte-identical, the new files exactly `GAME_hud.png`, `GAME_hud.bin`, `GAME_hud.json`, the receipts' added key `hud`, the 51
  originals unchanged. A blank glyph's empty rectangle was then allowed by both validators (the invented fixture has one): the
  recipes were pinned again and the content generated again (`gen_v10b`, `gen_v11cpub`: the same payload comparison).
- Staging (`stage_inc5b`): the installed check lists the HUD art ("73 elements, 4096x888, 486 radar walls for MAP1"), the
  version and the installed index name it; 168 content files identical to the generation.
- Existing checks deliberately changed: `tests/menu/s1_options.txt` and `s1_menu.txt` (VIEW RECORDS now opens its list page;
  the page entries count the list and OPTIONS again: 3/4/5 -> 5/6/7); `tools/test_s1_generate.py` (seven stages, recipes
  v10 / v11, the worker's inference stages with `hud`, v9 / v10 kept as history); `tests/menu/s1_race_end.txt` unchanged.

### 2026-12-04 05:45-06:10: GPU checks and the milestone video

- `shots1` (behind the GPU gate, free at once; the staged runtime and index `stage_inc5b2`, gen_v10b): the S1 race from the
  command line with the autopilot at 4:3 and 21:9 (the lights, green, TOTAL running from the first crossing with BEST LAP
  03:00:00, flat and with the shared default's slight 3D, the finish: 3RD POSITION 00:38:66 over the HUD stopped at TOTAL
  00:38:66, LAP TIME 00:00:00, BEST LAP 00:38:66, the instruments gone under the end camera) and VIEW RECORDS' track screen
  alone at 4:3, 16:9 and 21:9.
- Side by side with the DOSBox frames (`analysis/sbs_race.png`, `analysis/sbs_records.png`): the HUD's every element at the
  original's place (LAP, POSITION, the clock, the three clocks, the rev counter with km/h and gear, the radar), the end screen
  over the stopped HUD without the instruments; the records screen's title, headings, rows, chosen row colour and box match the
  original's frame line for line.
- `video1` (566 s, the product path `--menu` with `video_flow.txt`, 9480 frames at 1920x1080 with the sound rendered frame by
  frame): SCREAMER, the intro skipped, NORMAL GAME, the first car with the autopilot: LOADING, the lights over the original HUD
  (BEST LAP 03:00:00), the first crossing at race clock 5.24 s, three laps, the finish first at TOTAL 01:49:74 (GREAT! / 1ST
  POSITION / 01:49:74), PLAY AGAIN? NO (the race entered the records: best lap 35.44 s and total 109.74 s, row 1 under GRA), the
  S1 main page, OPTIONS, VIEW RECORDS' list, PALM TOWN: GRA 01.49.74 and GRA 00.35.44 in row 1, DOWN twice.
- **`sc/docs/videos/20261204_060516_s1_front_inc5b_hud_records.mp4`** (`cut_video.py`: 12.0-15.5, 30.0-31.5, 128.6-131.6,
  137.8-139.0, 150.4-156.2 s of the recording, picture and sound cut together; H.264 1920x1080 60 fps, AAC 48 kHz stereo, 15.0
  s, 19.8 MB): 0-3.5 s the lights (two red, then green) over the original HUD; 3.5-5 s mid-lap with TOTAL running and the
  radar; 5-8 s the finish, GREAT! 1ST POSITION 01:49:74 over the stopped HUD, the instruments going; 8-9.2 s PLAY AGAIN? and NO;
  9.2-15 s the records list leaving and PALM TOWN's records fading in with the race's total and best lap in row 1, the chosen
  total moving. Frames every 0.5 s inspected (`video1/video_sheet.png`). Sound: the race's song about -18 to -21 dBFS, the menu
  song and its MENU sounds after NO (-10 to -23 dBFS); peak 0.96, no full-scale sample.

### 2026-12-04 06:10-06:55: regressions

- Policy review before the regression: the new word-index comments of `src/S1Menu.h` named two of the original's headings and
  track names: replaced by neutral descriptions (comments only; the recording above used the runtime before this change).
- `regress1` (`build_and_test_inc5b.py`: the main template with the worktree as REPO, BUILD_NAME inc5b_final, the new
  `test_hud_assets` module and `s1_records.txt` required on the installed index; installed index `stage_inc5b2`, content
  gen_v10b): native 328 / 41 / 107 / 67 / 339 / 62, Python 389 with two failures, both existing checks of the old recipe and
  stage list (`test_s1_upscaler`: the default recipe file v9; `test_s1_cameras`: the cameras stage last). Both updated
  (deliberately changed: v10, and cameras then hud as the last two stages).
- `regress2` (the same, `--no-build`: only the two tests changed), runtime
  **5fcbd668ab2167917c817d0daac423146a7f15e22d73073f7d6575da038e80ae**: **PASS**. Native 328 / 41 / 107 / 67 / 339 (287 + 52) / 62;
  Python 389 (374 + 15: test_hud_assets 6, test_s1_generate 2, test_installation 4, test_s1_race_end 3), 0 failures, 0 skipped.
  Installed index: selector 24, s1_boot 42, s1_attract 37, s1_menu 91, s1_options 100, s1_name_track 81, s1_car_loading 76,
  s1_race_end 68, s1_records 86 (new), multiplayer 18, all passing; the development-content scripts at the baseline's counts
  (content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4, time_trial_s2 8, video_script 6,
  world_tour 12). Development index: all passing but the eight pack-requiring S1 scripts (s1_records the eighth).
- `racecmp1` (`compare_race_inc5b.py`, 643efbe's runtime 9ee5f070... (the r8 build) against 5fcbd668..., gen_v8b content, 75 s
  each): classic, classic normal, classic pro (exit 1 in both: the known body check), classic rookie, arcade, default: trace.csv
  and the test driver's step log **byte-identical** in every run.
- `stage_inc5b3`: the final runtime with gen_v10b in a fresh isolated installation: PASS (168 content files identical; the
  HUD art "73 elements, 4096x888, 486 radar walls for MAP1").
- The milestone video and the GPU shots were made with runtime 614cd249... (`stage_inc5b2`), whose source differs from the
  final one only in three comments of `src/S1Menu.h` and in two Python tests.
- `candidate.patch` and `files.txt` written (base 643efbe).
