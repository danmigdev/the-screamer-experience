# S1-072 increment 7a: the original Screamer 1 SPECIAL MODES page and TIME ATTACK

Created 2026-12-04 08:36:27. Board card S1-072, increment 7a of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments) (CONE CARNAGE and
SLALOM follow in 7b, once the original per-mode prop layouts and the knock-over cones exist: card S1-070). Detached worktree
`wt/s1-front-inc7a` at `afd8980` (uncommitted; the main session promotes it). Evidence, scripts and logs:
`sc/work/agent_s1_front/20261204_inc7a/` (local only). Builds on increments 5a-6 ([5a](20261204_030633_s1_front_inc5a_lights_end_playagain.md),
[5b](20261204_043930_s1_front_inc5b_hud_records.md), [6](20261204_062618_s1_front_inc6_replay.md)).

## Rules

- How the original's SPECIAL MODES page, TIME ATTACK, its runs, its ghost and its end look, move, sound and follow one another
  comes from measurements of the original running under DOSBox (guest-memory reads, its frame buffer, the DOSBox DAC, its own
  audio recording, screenshots of the DOSBox window only) and from the user's own data files read at run time. Never from the
  original's code. The original's `.ATK` ghost files are not a target: they are neither read nor mirrored (the game copy's
  REPLAYS folder is only listed: names and times). OpenScreamer (GPL-3.0) is read only as a behavioural reference; nothing is
  copied, ported or translated. Its notes were read to plan the session's keys (what to look for); every rule below rests on
  the session's own measurements.
- Every word (MENU.TXT, GAME.TXT) and glyph is read from the user's local pack at run time; code, tests and fixtures carry none
  of them (tests use invented words).
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`, at most 4
  threads, one heavy job at a time.
- DOSBox: at most two short sessions, started by the waiter (terminal in front, owner idle 15 s, no build of this agent
  running); keys only while DOSBox is already in front; screenshots of the DOSBox window only while it is in front; nothing to
  the speakers (SDL's disk driver); a fresh game copy, deleted afterwards; the CD image read-only.

## Steps

- [x] 1. Read the inventory, increments 4a-6, the front end, the race flow, the remaster's ghost, the policy; worktree,
      junctions, output folder.
- [x] 2. DOSBox session 1 (`dosbox/measure_attack.py`, dry-run first against a simulated game in every branch): SPECIAL
      MODES, NEW / RESUME, RESUME without a file, NEW and its runs, the ghost, the end texts, PLAY AGAIN?, RESUME with the
      file, where ESC goes.
- [x] 3. Measurements from session 1 (below); session 2 (`dosbox/measure_attack2.py`) prepared for what session 1 could not
      show.
- [x] 4. Pure models: the TIME ATTACK run (`src/S1Attack.*`: the ghost's recording, playback and file, the set-up, beaten or
      not, the end texts, POSITION), the pages in the front end.
- [x] 5. The front end, the run session (its recording, the ghost drawn from it, the end, keeping it, PLAY AGAIN? without a
      replay), the headless runs.
- [x] 6. Tests: native, menu scripts, headless runs, Python; build; full regression; staging; race byte-identity.
- [x] 7. GPU: the 15 s video with sound, side by side with the DOSBox captures.
- [x] 8. Inventory update, candidate.patch, files.txt, report.

## Measurements of the original

Sources (local only, `sc/work/agent_s1_front/20261204_inc7a/`, analysis scripts `an/*.py`, results `analysis/`): DOSBox session 1
(`dosbox/s1`, 331 s: a fresh copy; DIFF. ROOKIE; SPECIAL MODES, its lines and ESC; TIME ATTACK's NEW / RESUME, its lines;
RESUME without a ghost file, a few seconds of that run, ESC, NO; NEW, run 1 driven by the follower (one lap), its end,
PLAY AGAIN? YES, run 2 for 9 s, ESC, NO; RESUME with the file, 9 s, ESC, NO; ESC on NEW / RESUME; NEW and ESC on the name
ring; CONE CARNAGE and ESC on its name ring; ESC to DOS). Pages classified from the letter-cube records and the camera, the
sounds by cross-correlation of DOSBox's own recording with the user's MENU1-9 (`an/s1_sounds.py`), the texts by exact matching
of the user's GAMEH.FNT glyphs in the frame buffer (`an/t6_match.py`, `an/t7_span.py`), the cars from guest memory (the player's
record, LE 0x10F91C; the second car's record at guest 0x286F08 and its copy 0x9FD58), the REPLAYS folder by name and time only.

| What | Measured | Evidence |
|---|---|---|
| SPECIAL MODES | ENTER on the main page's SPECIAL MODES opens its page of three lines (MENU.TXT's TIME ATTACK, CONE CARNAGE, SLALOM) with MENU1, between the pages (no pull-back); its lines move with MENU2, silent at the ends; ESC: the main page with MENU1, its cursor on SPECIAL MODES | sounds 24.27-37.03 s (ncc 0.63-0.75, the ends 0.13-0.17); pages 31.7-48.8 s |
| TIME ATTACK's page | TIME ATTACK opens NEW / RESUME (MENU.TXT's second NEW / RESUME) with MENU1; lines MENU2, silent at the ends; the page keeps its chosen line from one visit to the next (UP / DOWN sounded or not after three later visits); ESC: SPECIAL MODES with MENU1, on TIME ATTACK | sounds 47.50-58.85, 109.53, 222.26, 274.23, 285.68 s; page 285.9 s |
| NEW and RESUME | MENU4; the pages left as NORMAL GAME's (the camera pulled back, z 4100 -> 15913 in 0.54 s, the 0.5 s fade), the name ring fading in; then the track row and the car row (their ENTERs silent), LOADING and the run | sounds 58.85 / 110.83 / 223.57 s (ncc 0.95-0.97); DAC and camera 118.2-119.4 s |
| ESC on the name ring | from TIME ATTACK: back to NEW / RESUME (MENU1); from CONE CARNAGE: back to SPECIAL MODES (MENU1) | pages 305.0 / 324.5 s, sounds 292.79 / 312.27 s |
| CONE CARNAGE | ENTER: MENU4, the pages left, the name ring (the mode itself: increment 7b) | 306.46 s, 319.7 s |
| RESUME without a file | the run alone from the 9th grid place (the start of the ninth racing line, -800 0 -18500), the BEST LAP clock 00:00:00 | player record at 80 s; HUD |
| The run | one lap (LAP 1/1), alone, the normal start lights (green 6.03 s after the run's start); TOTAL and LAP TIME from the first crossing of the line (gt 11.26), as NORMAL GAME | screenshots 78-84, 130-136 s; ROI |
| BEST LAP | 00:00:00 without a ghost and still 00:00:00 after the finished lap (no lap takes it); with a ghost its time (00:37:14, run 1's TOTAL), on RESUME too | HUD crops (`analysis/s1_hud.png`) |
| The end | finished: the end screen's text YOU MADE IT! (GAME.TXT 14) alone at y 180, centred (2 floor((320 - w / 2) / 2)), ramp 2 (10 210 of 10 210 ink pixels exact), from the frame the run is over (gt 48.40) for 5.02 s (the clock stopped at 53.42), the end camera on the replay posts (1500 units, as NORMAL GAME), the car braked to a stop; then PLAY AGAIN? (no replay) | `an/t7_span.py`, ROI 176.5-182.3 s |
| Kept | the game copy's REPLAYS folder held MAP1.ATK from the end screen's end (its time 182.27 s: the clock's stop), not 2 s after the finish | `replays.json` |
| PLAY AGAIN? YES | the 0.5 s fade, then the same run fades in (no LOADING) with a second car: the run kept, replayed from its own grid place (the 9th) on the run's clock from the start (its place at the same clock as run 1's player record, within one 1/50 s step), the player now from the 10th place (2600 0 -18500); POSITION 2 for a moment while the ghost leads | DAC 189.2-190.3 s; guest dumps `run 2_*` against the ROI of run 1 (`an/t3_ghost_vs_run1.py`) |
| RESUME with the file | the same: the kept run as the second car from the 9th place, the player from the 10th, BEST LAP at its time | guest dumps `run R2_*` |
| PLAY AGAIN? NO, ESC | the main page (MENU1) on SPECIAL MODES | sounds 89.64 / 202.55 / 254.40 s, line sounds after |
| Records | not entered: the record tables (guest 0x28E450 ..) stayed fresh after a finished 37.14 s lap and its PLAY AGAIN? | guest dumps `run 2_pa`, `run R2_pa` |

Not seen in session 1 (session 2 prepared: `dosbox/measure_attack2.py`): the ghost on screen (it started beside the player and
both drove at full pace: it never came into the chase view), its car when the player drives another one, a run slower than the
ghost (TRY AGAIN), a second kept run (the places alternating), NEW with a file kept, TIME OVER with a ghost, the cursor of
SPECIAL MODES' page.

## The ghost: what the run drew, not the original's file (evidence)

The original's ghost is the kept run replayed on the run's clock (measured: its car's place at every clock equal to the kept
run's within one 1/50 s step). The remaster keeps what its run drew instead: per frame of the run's clock (at most 60 a second)
the player's car's drawn parts (body, wheels, glass: their world matrices) and its progress round the lap, from the run's start
(the grid, the lights) to the frame it is over. The ghost is drawn from them with the scene's ghost draws (the time trial's:
`ScreamerScene::ConfigureGhost` / `PlaceGhost`), which are not a car of the race: nothing simulates them and nothing collides
with them (checked: the same run with and without the ghost drives the same, to the bit). Increment 6's replay states could not
be used for it: a replay draws through the scene's cars, and a car of the scene is simulated and collides. The file keeps 6's
plumbing (`src/S1File.h`, shared with `src/S1Replay.cpp`, which keeps its format byte for byte): "TSES1ATK" version 1, the
header (the track, its content id, its .scrm's name and size, the car's content id and model, the grid place, the time, the
name), the frames packed (an XOR with the frame before, byte planes, XPRESS Huffman) and checked by a CRC-32; another format or
version, a damaged or truncated file, a header that lies are refused with a message. About 0.6 MB for a 50 s run (3035 frames
of 10 parts).

## Behavioural constants

The 9th grid place without a ghost and the other of the last two with one (`s1attack::kFirstSlot`, `kSecondSlot`), one lap, the
end text's place y 180 (the end screen's line, centred as the race screen centres it), its 5.02 s hold, the BEST LAP clock at the
ghost's time or 0 (no lap takes 0), POSITION 2 while the ghost leads, PLAY AGAIN? after the end screen with no replay, the page
sounds (MENU1 / MENU2 / MENU4) are the original programs' behaviour, measured at run time (none of the user's data files holds
them). The words (MENU.TXT's TIME ATTACK, CONE CARNAGE, SLALOM, NEW, RESUME; GAME.TXT's TRY AGAIN and YOU MADE IT!) and the glyphs
are read from the user's files through the local generation; tests use invented words. MENU.TXT's line numbers (26: TIME
ATTACK's NEW / RESUME, the file's second pair; 28: SPECIAL MODES' three lines) and GAME.TXT's (13, 14) are places in the user's
files, as 3a-6's.

## Design

- **Models** (`src/S1Attack.*`, pure): `S1Ghost` (the recording, `Sample` at the run's clock: a recorded frame exactly, between
  two interpolated, nothing before the first or after the last; the file and its refusals), `S1AttackSetUp` (the player's grid
  place and the BEST LAP clock from the ghost), `S1AttackBeats`, `S1AttackEndLines`, `S1AttackPosition`, `s1attack::GhostFile`
  (`s1_ghost_t<n>.s1gh` in the S1 profile's folder: the stored ghost per track lives with the profile; the profile file itself
  is unchanged, so a 6 profile loads as it was). `S1RaceClocks` (5b): a lap to beat of 0 is never taken (TIME ATTACK without a
  ghost, measured); every other value as before.
- **Front end** (`src/Frontend.*`): `ScreenId::S1Special` and `S1Attack` (letter-cube pages; NEW / RESUME keeps its line), MAIN's
  SPECIAL MODES opens its page, TIME ATTACK its NEW / RESUME page; CONE CARNAGE and SLALOM are not shown until 7b (owner decision
  9, below: the page offers TIME ATTACK alone); NEW / RESUME leave the pages for the
  name ring (ESC there: back to NEW / RESUME), the track and car screens; CAR SELECTION's ENTER builds the run (`BuildS1Attack`:
  kind `s1attack`, `--opponents 0 --grid-line S --laps 1 --s1-attack --s1-attack-out FILE [--s1-attack-ghost FILE]`, the start
  lights, LOADING, the S1 OPTIONS' difficulty, DETAIL and MUSIC, the BEST LAP clock); RESUME's ghost must be whole, of this
  version, of the installed .scrm (name and size) and its car (else the run has none, as without a file). PLAY AGAIN? YES: the
  same run again (`--s1-race-again`), against the run just kept (its file, the other place, the clock at its time) or the same
  ghost as before; NO: the main page on SPECIAL MODES. No record is entered.
- **Engine**: `--grid-line N` (a single-player race alone starts on racing line N); `RaceSession::Progress()`;
  `ScreamerScene::ModelIndexOf` (the ghost's car after `--player-car`'s swap) and `GhostDrawStart`.
- **Run session** (`src/main.cpp`, `S1AttackFlow`, shared by the window and the headless check): the ghost's draws configured
  before the scene's first update; every frame the ghost at the run's clock and the run recorded until it is over; POSITION
  against the ghost; at the over frame beaten or not; the end text; at the end screen's end a beaten run kept, then PLAY AGAIN?.
  No replay is recorded or shown. Races without `--s1-attack` are untouched.
- **Headless**: `--s1-race-start N --s1-attack --sim-only S` checks the end text, kept exactly when beaten (its place and time),
  the ghost drawn exactly as its run drew its car, no replay, the 5.02 s hold, YES's launch (the kept ghost, the other place, the
  clock) and NO's page (the main page on SPECIAL MODES); `--s1-pose-log` writes the run's car and the ghost for the
  cross-process checks.

## Open points

- **The ghost's look and car on the original**: session 1 never had the ghost in the chase view (it started beside the player
  and both drove at full pace). The remaster draws it with its translucent ghost (the time trial's: dithered, not ray traced)
  and with the car it was recorded with. Session 2 (`dosbox/measure_attack2.py`: the player waits on the grid, the ghost drives
  ahead; a run on another car) would settle both; it waits for the terminal to be in front with the owner idle.
- **TRY AGAIN**: its place is inferred (YOU MADE IT!'s line, y 180; the original's end screen draws one line there).
- **NEW with a ghost kept**: here NEW races without a ghost and its finished run is always kept (it beat no ghost), replacing a
  faster ghost kept before; session 1 did not show what the original does then.
- **A second kept run**: the places alternate by the rule measured once (9th without a ghost, the 10th against it); a second
  keep (the next run from the 9th again) follows from it, not seen.
- **The ghost after its finish**: it is not drawn after its recording's last frame (the frame its run was over).
- **SPECIAL MODES' own line kept or not**: with TIME ATTACK alone on the page (owner decision 9) it does not arise; 7b, with three
  lines again, should measure it (the original's NEW / RESUME keeps its line).
- **The ghost file's size**: about 0.6 MB for a 50 s run (the original's own file is smaller: it keeps one place a frame).

## Log

### 2026-12-04 08:36

- Worktree `wt/s1-front-inc7a` (detached at afd8980) with junctions `game`, `third_party`, `work`; output folder.
- Existing captures: no earlier session reached SPECIAL MODES' page beyond its opening sound (3b: MENU1, ESC back MENU1).
- The session script classifies the menu page online from the letter-cube records (checked offline on 3a's recording: the
  first record's row is 928 on MAIN, 1312 on OPTIONS, -224 on NEW / RESUME; 160 expected on a three-line page) and the screen
  from the rendered camera; dry-run against a simulated game in five branch combinations (`dosbox/dryrun_attack.py`).
- Waiter started (`dosbox/wait_and_run.py`, at most 45 min).

### 2026-12-04 08:45-08:51: DOSBox session 1 (`dosbox/s1`, 331 s)

- Started by the waiter (`dosbox/wait_and_run.py`: the terminal in front, the owner idle 20 s); DOSBox came to the front by
  itself and stayed there (0 screenshots dropped, no key skipped). A fresh copy, the CD image read-only, SDL's disk audio driver,
  DOSBox's own wave capture. 3321 screenshots, all of the DOSBox window only (contact sheets `analysis/sheets_s1`,
  `analysis/tiny_s1.png`): none deleted. The extra log of the menu's object records did not start (its folder did not exist
  yet); the online page checks read the records directly and worked throughout.
- Observation: DOSBox's own log opens its MIDI device (win32), as in every earlier session; session 2's configuration switches
  it off (`mpu401=none`, `mididevice=none`).

### 2026-12-04 08:51-09:30: analysis, implementation, first checks

- Measurements above. Session 2 written and dry-run (`dosbox/dryrun_attack2.py`, both branches); its waiter has been waiting
  since 08:58 (another program was in front: the waiter never asks for the focus).
- Code as in "Design". Builds `inc7a` (build1-4: compile errors fixed, a C4456 of the new code fixed; the two C4456 warnings left
  are older code's). Native `test_s1_attack` 893 checks; `tests/menu/s1_special.txt` 133 checks on the staged index of 6;
  `s1_boot.txt`, `s1_options.txt` changed (below); headless runs `h2/` (`attack_runs.py`): every path's own checks pass, the
  ghost drawn as its run drew its car at all 3035 frames, the same run with and without the ghost identical to the bit (2936
  frames); `tools/test_s1_attack.py` 9 tests.
- Staged installation `stage_inc7a` (this runtime with gen_v10b, unchanged): PASS, 168 content files identical.

### 2026-12-04 09:25-09:40: GPU check of the product path, the final regression started

- `video1` (behind the GPU gate, free at once; the staged runtime of `stage_inc7a`, the product path `--menu` with
  `video_flow.txt`, 1920x1080 with its sound, 8100 frames): the intro skipped, the main page, SPECIAL MODES' page flying in, its
  lines, SLALOM refused with the line, TIME ATTACK's NEW / RESUME page, NEW and the pull-back, the name ring, the track and car
  rows, LOADING, run 1 alone from the 9th place (the lights, BEST LAP 00:00:00, POSITION 1), YOU MADE IT! with the end camera,
  kept (00:39:34 from the 9th place), PLAY AGAIN?, YES: run 2 from the 10th place against the ghost (BEST LAP 00:39:34, POSITION 2
  while it leads, the ghost translucent beside and ahead in the tunnel, overtaken), YOU MADE IT!, kept again (00:37:70 from the
  10th place) (`video1/sheet.png`, `video1/scan_sheet.png`). Found: the refusal line and the page's hint overlapped at the
  bottom of the page; fixed (the hint is left out while the line is lit, as under NETWORK NOT FOUND).
- Side by side with session 1's DOSBox frames (`analysis/sbs_video1.png`): SPECIAL MODES' page and NEW / RESUME match the
  original's layout, words and logos; YOU MADE IT! at the same line; the run's grid from the 10th place with the same view of
  the start straight. Neither the original's nor ours shows the ghost on the grid (it stands beside, out of the chase view).
- The final build and regression (`regress1`, `build_and_test_inc7a.py`) started with every source as it will be handed back.

### 2026-12-04 09:35-09:45: regressions; session 2 not run

- `regress1` (`build_and_test_inc7a.py`: the main template with the worktree as REPO, BUILD_NAME inc7a_final, the new native
  `test_s1_attack`, the new Python module `test_s1_attack` and `s1_special.txt` required on the installed index; installed index
  `stage_inc7a`, content gen_v10b), runtime 46af8a7a...: **PASS**. Native 328 / 41 / 107 / 67 / 339 / 62 / 2762 as the baseline
  (main r10) and `test_s1_attack` 893; Python 406 tests (397 + 9), 0 failures, 0 errors, 0 skipped; installed index: every S1
  script, the selector and multiplayer passing (`s1_special.txt` 133), the development-content scripts failing exactly as the
  baseline (content_index 1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4, time_trial_s2 8,
  video_script 6, world_tour 12); development index: everything passing but the ten pack-requiring S1 scripts (`s1_special.txt`
  the tenth). Sources unchanged during the run.
- Deliberately changed existing checks: `s1_boot.txt` (42 -> 37 checks: SPECIAL MODES opens its page now; the remaster's time
  trial stand-in, its race, results and CONTINUE are no longer reached from the S1 page), `s1_options.txt` (100 -> 102: SPECIAL
  MODES' run is TIME ATTACK's one lap with the S1 OPTIONS' difficulty, DETAIL and MUSIC, left with ESC / NO, instead of the
  time trial's own laps); on the development index the same two scripts fail at their start as before (29 of 37, 86 of 102).
- `racecmp1` (`compare_race_inc7a.py`, afd8980's main build `86c6b4d0...` against `inc7a_final` `46af8a7a...`, gen_v8b's track):
  classic, classic_normal, classic_pro, classic_rookie, arcade, default: exit codes, trace and step logs byte-identical. **PASS**.
- `s1racecmp1` (`compare_s1race_inc7a.py`, the same two runtimes, gen_v10b): NORMAL GAME's headless S1 race (a finished race
  with its replay to its end, a race out of time with YES, a race with an invented BEST LAP and YES): the race log, the pose log
  of the race and its replay, and the replay file byte-identical. **PASS**.
- Staged again with the final runtime (`stage_inc7a2`): PASS, 168 content files identical.
- DOSBox session 2 was never started: its waiter (`dosbox/wait_and_run2.py`, 08:58-09:43) never found the terminal in front
  (a trading terminal and a browser were in front, the owner at work); it gave up without launching DOSBox. No keys were sent,
  no capture was made.

### 2026-12-04 09:44-09:58: the milestone video

- `video2` (behind the GPU gate, free at once; the final runtime staged as `stage_inc7a2`, runtime 46af8a7a...; the same flow,
  8100 frames at 1920x1080 with its sound; peaks 3.1 GB VRAM, 62 C, 78 W): as `video1`, the refusal line now alone under the
  page (`video2/sheet.png`); run 1 kept (00:39:34 from the 9th place), run 2 against it kept again (00:37:70 from the 10th).
- **`sc/docs/videos/20261204_094412_s1_front_inc7a_time_attack.mp4`** (`cut_video.py`: 4.2-6.0, 7.3-8.1, 9.5-11.3, 66.6-68.6,
  72.0-73.6, 77.9-80.4, 103.8-108.3 s of the recording, picture and sound cut together; H.264 1920x1080 60 fps, AAC 48 kHz
  stereo, 15.0 s): 0-1.8 s the main page and SPECIAL MODES' page flying in; 1.8-2.6 s SLALOM refused (NOT AVAILABLE YET); 2.6-4.4
  s TIME ATTACK's NEW / RESUME and NEW's pull-back; 4.4-6.4 s run 1 crossing the line, YOU MADE IT! with the end camera; 6.4-8.0
  s PLAY AGAIN?; 8.0-10.5 s YES: the fade, run 2 on the grid from the 10th place, BEST LAP 00:39:34; 10.5-15 s run 2 in the
  tunnel with the ghost translucent on its left, POSITION 2, then overtaking it. Frames every 0.5 s inspected
  (`video2/video_sheet.png`, `video2/video_frames/v_11.00.png`). Sound: the menu song with MENU2 / MENU1 / MENU4 where the keys
  are (`an/our_sounds.py` on the recording: the same samples as the original's for the same keys, the refusal and the
  screens' ENTERs silent), the race's song in the runs (-15 to -21 dBFS), silent through YES's fade (8.5 s), peak 0.94, no
  full-scale sample.
- Side by side with session 1's DOSBox frames (`analysis/sbs_video2.png`): SPECIAL MODES' page (SLALOM chosen), NEW / RESUME,
  YOU MADE IT! at the same line, PLAY AGAIN?, run 2 on the grid from the 10th place with the same view of the start straight.
  Visible differences: the remaster's line under the page (CONE CARNAGE / SLALOM refused), the HD car and the remaster's HUD
  corners anchored to the wide screen (outside the 4:3 crop); the ghost has no original frame to compare with.
- A second waiter for session 2 started at 09:56 (at most 25 minutes).

### 2026-12-04 10:04-10:05: DOSBox session 2 (`dosbox/s2`, 54 s): stopped by the focus rule

- The second waiter found the terminal in front with the owner idle 15.5 s and launched session 2 at 10:04:28 (its busy check
  knows builds, encodes and tse.exe, not the regression's Python tests, which were running). DOSBox came to the front by itself;
  keys: the wave capture, the attract skip, OPTIONS, DIFF. ROOKIE, ESC. Then DOSBox was no longer in front: the script sent no
  further key (its rule: a key only while DOSBox is in front) and stopped; the harness closed DOSBox 54 s after its start. 270
  screenshots kept, all of the DOSBox window (`analysis/tiny_s2.png`); 310 grabs dropped unwritten while it was not in front.
  Nothing of TIME ATTACK was reached: the open points above stay open. It counts as the second and last session.
- Both sessions' game copies (`dosbox/s1/C`, `dosbox/s2/C`, 30 MB each; session 1's REPLAYS held MAP1.ATK, never opened)
  deleted from their real paths (no junction, no Recycle Bin).

### 2026-12-04 10:00-10:20: owner decisions 9 and 10 (relayed by the coordinator)

- **Decision 9: what cannot be played is not shown** (overrides the "shown and refused" default of 4a / 4b and this increment's
  brief). Applied: TRACK SELECTION's row is the unlocked tracks that are installed (`Frontend::S1RowTracks`; MAP1 alone: one
  track, no arrow: the arrows only point towards other shown tracks); CAR SELECTION's row the drivable cars only
  (`S1RowCars` with `S1CarDrivable`: unlocked, the HD model and classic data installed, automatic; today the Shadow automatic
  alone); VIEW RECORDS' list the installed tracks only (`S1RecordsListRows`; the others' tables stay in the profile); SPECIAL
  MODES' page TIME ATTACK alone. Removed with their tests: the rows' refusal lines (TRACK NOT INSTALLED, CAR NOT INSTALLED,
  MANUAL GEARBOX NOT AVAILABLE, CAR LOCKED, NO CLASSIC DRIVING DATA: `S1TrackRefused`, `S1CarRefusal` / `S1CarRefused`, the
  `SelectLayer` message and its drawing, the menu-test verbs `s1-refused` and `s1-car-refused`), this increment's NOT AVAILABLE YET
  (`S1PageLine`, its drawing, `s1-page-line`) and SPECIAL MODES' kept line. Kept: the unlock level, the stored last track and car
  (a stored choice no longer shown opens on the first shown item), the records screen's refusal of a kept replay whose track file
  or car is no longer the installed one (reachable: the track is listed; REPLAY NOT READABLE, TRACK NOT INSTALLED, CAR NOT
  INSTALLED there), `expect s1-drivable` (now `S1CarDrivable`).
- **Decision 10: the HUD**: S1 races keep following the shared HUD setting (no flat HUD forced). No change; recorded in the
  inventory's section 6 with decision 9.
- Deliberately changed menu checks (installed index): `s1_name_track.txt` 81 -> 67 (the row of three tracks, its slides, gate and
  refusal line become a row of one: `s1-row 1`, LEFT / RIGHT silent at both ends); `s1_car_loading.txt` 76 -> 60 (the row of twelve
  cars, its slides, gate, held keys and two refusal lines become a row of one: `s1-cars 1`, LEFT / RIGHT silent at both ends; the
  four `s1-drivable` checks kept); `s1_records.txt` 86 -> 78 (the list of six becomes the installed track alone: `no-key track2`,
  `no-key track6`, DOWN silent; the visit to the sixth track's records is gone); `s1_special.txt` 133 -> 122 (TIME ATTACK alone:
  `no-key cones`, `no-key slalom`; the lines' moves, the kept line and the refusal line are gone). `s1_replay.txt`,
  `s1_options.txt` and the other scripts pass unchanged. `tools/test_s1_front_flow.py` runs `s1_special.txt` on its synthetic pack
  too (14 tests). The rows' gate, ends and arrows stay checked by the native model tests (`test_s1_menu`); the car
  row's held-key rule (the front end's) is no longer reachable with one car on the installed index.
- The milestone video above showed the refused lines; it is recorded again with the final runtime (below).

### 2026-12-04 10:01-10:20: the final regressions (after owner decision 9)

- `regress2` (`build_and_test_inc7a.py`, BUILD_NAME inc7a_final, installed index `stage_inc7a2`, content gen_v10b), runtime
  **f345ff8d57ece543ef7e8ba3982a1d2779938899d5728dacaff4d8f7e9624f73**: **PASS**. Native 328 / 41 / 107 / 67 / 339 / 62 / 2762 as the
  baseline (main r10) and `test_s1_attack` 893; Python 407 tests (397 + 9 `test_s1_attack` + 1 `test_s1_front_flow`), 0 failures,
  0 errors, 0 skipped; installed index: every S1 script, the selector and multiplayer passing (`s1_special.txt` 122), the
  development-content scripts failing exactly as the baseline (content_index 1, options_roundtrip 3, pause_results 7,
  quick_race_s1 19, rally_race 4, time_trial_s2 8, video_script 6, world_tour 12); development index: everything passing but the
  ten pack-requiring S1 scripts. Sources unchanged during the run (DOSBox session 2 ran during its Python tests: CPU only).
- Changed check counts against the baseline (all deliberate, listed above): `s1_boot.txt` 42 -> 37, `s1_options.txt` 100 -> 102,
  `s1_name_track.txt` 81 -> 67, `s1_car_loading.txt` 76 -> 60, `s1_records.txt` 86 -> 78, `s1_special.txt` new (122); on the
  development index the same scripts fail at their start as before (29 / 37, 86 / 102, 56 / 67, 44 / 60, 56 / 78, 95 / 122).
- `racecmp2` (afd8980's main build `86c6b4d0...` against `f345ff8d...`): classic, classic_normal, classic_pro, classic_rookie,
  arcade, default byte-identical (exit codes, traces, step logs). **PASS**. `s1racecmp2`: NORMAL GAME's headless race and its
  replay (race log, pose log, replay file) byte-identical. **PASS**.
- Staged with the final runtime (`stage_inc7a3`): PASS, 168 content files identical.

### 2026-12-04 10:11-10:25: the milestone video again (owner decision 9)

- `video3` (behind the GPU gate, free at once; the final runtime staged as `stage_inc7a3`, f345ff8d...; `video_flow3.txt`, 7800
  frames at 1920x1080 with its sound; peaks 2.7 GB VRAM, 57 C, 75 W): SPECIAL MODES' page with TIME ATTACK alone, NEW / RESUME,
  NEW, the name ring, TRACK SELECTION with PALM TOWN alone and no arrow, CAR SELECTION with the Shadow automatic alone and no
  arrow, LOADING, run 1 kept (00:39:34 from the 9th place), PLAY AGAIN?, YES, run 2 against it from the 10th place, kept again.
- **`sc/docs/videos/20261204_094412_s1_front_inc7a_time_attack.mp4`** replaced by this cut (`cut_video.py`: 4.2-5.9, 6.0-7.9,
  9.2-10.0, 10.6-11.6, 63.2-65.4, 68.8-70.2, 74.9-77.4, 100.0-103.5 s of the recording; H.264 1920x1080 60 fps, AAC 48 kHz stereo,
  15.0 s): 0-1.7 s the main page, SPECIAL MODES' page flying in with TIME ATTACK; 1.7-3.6 s its NEW / RESUME page, NEW and the
  pull-back; 3.6-4.4 s TRACK SELECTION (one track); 4.4-5.4 s CAR SELECTION (one car); 5.4-7.6 s run 1 across the line, YOU MADE
  IT! with the end camera; 7.6-9.0 s PLAY AGAIN?; 9.0-11.5 s YES: the fade, run 2 on the grid from the 10th place, BEST LAP
  00:39:34; 11.5-15 s run 2 in the tunnel with the ghost translucent ahead on its left, POSITION 2. Frames every 0.5 s inspected
  (`video3/video_sheet.png`, `video3/video_frames/v_12.50.png`). Sound: the menu song with MENU2 / MENU1 / MENU4 at the keys
  (`an/our_sounds.py`: the original's samples for the same keys; the track, car and YES ENTERs silent), the race's song in the
  runs (-15 to -20 dBFS), silent through YES's fade (9.5 s), peak 0.95, no full-scale sample.
- Side by side with session 1's DOSBox frames (`analysis/sbs_video3.png`): the same page words and places (ours shows TIME ATTACK
  alone, decision 9), NEW / RESUME, YOU MADE IT! at the same line, PLAY AGAIN?, run 2 on the grid from the 10th place.
