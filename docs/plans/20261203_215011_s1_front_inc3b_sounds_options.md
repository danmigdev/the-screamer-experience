# S1-072 increment 3b: the original Screamer 1 menu sounds and the effects of its OPTIONS

Created 2026-12-03 21:50:11. Board card S1-072, second half of increment 3 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc3b` at `2b4257d` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261203_inc3b/` (local only). Builds on increment 3a
([plan](20261203_203025_s1_front_inc3a_menu_scene.md)).

## Scope

1. **Menu sounds (M4).** A small sound-effect player on XAudio2: the pack's MENU1-9 samples at their MENU.DTR volume,
   pitch and pan, under the music, at the shared Settings volume. Every action of today's S1 pages (line, value, page,
   game start, ESC, the championship's page) and the mapping of the later screens' actions (car / track, name letter
   and position, record row, cheat), measured on the original.
2. **The options' effects** on the Screamer 1 sessions started from the S1 pages only: LAP NUMBER (laps), DIFFICULTY
   (difficulty file A / B / C: the checkpoint clock; the opponents' pace where the remaster's AI has a parameter),
   DETAIL (how far the game draws; decision 7), MUSIC (the S1 sessions' music), SPEECH (stored only).
3. **The cube punctuation**: the full stop and the colon drawn as small rings.

## Rules

- Behaviour measured on the original under DOSBox (its own audio recording, guest-memory reads, screenshots of the
  DOSBox window only) and read from the user's data files; never from the original's code. OpenScreamer is a
  behavioural reference only; nothing is copied, ported or translated.
- Every sample, word and picture is read from the user's local pack at run time; tests use synthetic fixtures.
- World, Screamer 2, Rally, multiplayer, the shared World menu look, arcade driving and the classic driving physics
  keep their behaviour. The classic race with the default options (NORMAL, 3 laps, HI) behaves exactly as before.
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`; CPU work BelowNormal, affinity 0xF0, `/MP4`.
- DOSBox: at most two short sessions; keys only while DOSBox is already in front, never forcing focus; screenshots of
  the DOSBox window only while it is in front; nothing to the speakers.

## Steps

- [x] 1. Read the inventory, increment 3a, the pack, the music player, the classic data; worktree, junctions, folder.
- [x] 2. DOSBox session 1: the menu's sounds (DOSBox's own wave capture), MUSIC OFF / ON.
- [x] 3. DOSBox session 2: races (planned three: DETAIL LOW / MID / HI with ROOKIE / NORMAL / PRO; one ran, see the log).
- [x] 4. Analysis: sample per action, level, pan, pitch; far depth per level; opponents' speeds at NORMAL.
- [x] 5. Sound mapping and mixer (pure), the music player's effects, the front end's sound events, tests.
- [x] 6. Options' effects: laps, difficulty file, AI pace, view distance, S1 music; tests.
- [x] 7. Punctuation: cause, fix in the generation (recipes Real-ESRGAN v8 / CPU v9), payload comparison.
- [x] 8. Build, full regression, isolated staging, headless race comparison before / after.
- [x] 9. GPU: MAP1 at LOW / MID / HI, the fixed punctuation, the 15 s video with sound.
- [x] 10. Inventory update, candidate.patch, files.txt, report.
- [x] 11. Rework after the coordinator's review (2026-12-03/04): the difficulty pace from the driving data (version 4),
  invented sound tables, the DETAIL depths' provenance, the stale staging folders; regenerate, rerun, new patch.

## Open points

- Not measured on the original (focus lost in both DOSBox sessions): ESC on the name ring and on the track screen, ESC on
  MAIN (the remaster's ESC to the selector stays silent), PLAY AGAIN?, the race song with MUSIC OFF, LOW / MID on the
  screen and ROOKIE / PRO at runtime (their values come from the HI race's memory and MAP1's files, NORMAL confirmed at
  runtime). The alphabet turn on the name ring was silent in one measurement (two keys); increment 4 should confirm it.
- MENU8 was never heard; no action plays it.
- The difficulty pace is the track's (its files' means, from the driving data); per-car rows, the catch-up, the brakes
  and the lap markers' pace belong to the original-AI content card (R11). The PRO headless race trips the existing sim-only body
  check once on a hard car-car contact (the classic contact's knock response, unchanged here).
- DETAIL HI keeps the engine's full drawing (farther than the original's 171 m); LOW drops nothing more than MID until
  the moving scenery exists.
- The S1 menu session's effects run on the music player's thread with 10 ms blocks; other sessions are unchanged. The
  installed launcher starts the runtime in its version folder, where the CD image is not found (as before this
  increment): the milestone video ran the installed version's runtime from the sc checkout, with the arguments the
  launcher gives it.
- SPECIAL MODES' stand-in sounds MENU4 (it leaves the pages); the original's SPECIAL MODES opens its page (MENU1):
  increment 7.

## Log

### 2026-12-03 21:50

- Worktree `wt/s1-front-inc3b` (detached at 2b4257d) with junctions `game`, `third_party`, `work`.
- The pack (gen_v7b): MENU1-9.RAW are unsigned 8-bit mono (128 = silence), 0.20-3.51 s at 11025 Hz; MENU.DTR's
  SOUND_FX gives all nine rows the same volume 0x7fff, pitch 0x10000 (1.0) and pan 0x01000000.
- Punctuation cause found: the letter-cube texture's frames are upscaled by Real-ESRGAN; on the tiny isolated dots of
  '.', ':' and ';' the network draws the dim face's dot as a bright ring with a dark centre and the bright face's dot as
  a round disc (`work/.../punct/frames_sheet.png`, `marks.png`). The other glyphs come out well.

### 2026-12-03 22:03-22:18: the two DOSBox sessions

Evidence: `sc/work/agent_s1_front/20261203_inc3b/dosbox/` (local only): `measure_sounds.py`, `measure_races.py`, `s1/`,
`s2/` (DOSBox's own recordings `capture/starth_000.wav`, the backup recordings of SDL's disk driver, keys, logs, the
screenshots of the DOSBox window), `an1_sounds.py` .. `an5_detail.py`, `analysis/`. Fresh game copies (no CHOICE.DAT),
the CD image read-only, guest memory read only. Nothing reached the speakers: SDL's 'disk' audio driver wrote DOSBox's
output to a file; DOSBox's own wave capture (Ctrl+F6) was started by a key sent while DOSBox was in front.

- Session 1, 22:03:32-22:06:17 (165 s): DOSBox came to the front by itself; 76 keys through the attract skip, MAIN,
  NETWORK GAME, OPTIONS (every value, MUSIC OFF / ON / OFF), VIEW RECORDS (the list, a track's records screen, its rows),
  CHAMPIONSHIP, SPECIAL MODES, the cheat word TAZOR, NORMAL GAME to the name ring and the track screen. At 138.3 s
  DOSBox was no longer the foreground window (another window came to the front): the script stopped sending keys (the
  rule), the track and car screens, the ESCs back from them and ESC on MAIN were not measured in this session. 30
  screenshots, all of the DOSBox window only (checked); 0 dropped.
- Session 2, 22:16:22-22:18:02 (100 s): DOSBox in front by itself; NORMAL GAME with the track and car screens' LEFT /
  RIGHT and ESC, a race on MAP1 (HI, NORMAL): the grid (two screenshots, guest RAM twice) and 18 s of the opponents'
  records after the green light. At the race's end (about 98 s) DOSBox was no longer in front: ESC to PLAY AGAIN? could
  not be sent and the session ended there. The LOW / ROOKIE and MID / PRO races (and the race with MUSIC OFF) did not
  run. Both sessions of this increment are used: what they could not capture is listed under "Not measured".

### Measurements (both sessions)

| What | Measured | Evidence |
|---|---|---|
| Sample per action | MENU1 a page opens (OPTIONS, NEW / RESUME, SPECIAL MODES' page, VIEW RECORDS' list, the main page after the intro skip) and every ESC back to a page (records screen, records list, OPTIONS, NEW / RESUME, SPECIAL MODES); MENU2 a line moves (MAIN, OPTIONS, NEW / RESUME, the records list); MENU3 every OPTIONS value (DETAIL, DIFF., LAP NUMBER, SPEECH, MUSIC); MENU4 NORMAL GAME to the name ring and a track's records screen; MENU5 a record row; MENU6 the name's letter position (UP / DOWN); MENU7 track and car LEFT / RIGHT; MENU9 TAZOR completed (on the R). MENU8 not heard | 88 key windows, normalised cross-correlation 0.44-0.96 for the samples heard (0.10-0.20 where nothing played) |
| Silent | a line move at the ends of a list, LEFT / RIGHT on the pages, NETWORK GAME, the alphabet LEFT / RIGHT on the name ring, ENTER name -> track, ENTER track -> car, ENTER car -> loading, ESC car -> track, the cheat's first four letters | the same windows |
| Rate, pitch | 11025 Hz (MENU.DTR pitch 0x10000), best of 8000 / 11025 / 16000 / 22050 | the first match |
| Level, pan | every sample at 0.88-1.04 of its full scale (8-bit) on both channels, left = right within 2 % (centred); the menu song, CD track 03, at 1.000 of the CD's scale (correlation 1.000) in the same mix: the effects at the music's level | least-squares gains per channel |
| MUSIC OFF | the menu song (CD track 03) goes on unchanged through MUSIC OFF, ON, OFF and to the end of the session (its position follows the clock, offset constant); the option does not stop a song already playing | `analysis/music_positions.json` |
| DETAIL | in the game's data object at the HI race: the far depths per level -27808, -27808, -43808 (LOW, MID, HI; 108.6 / 108.6 / 171.1 m); the pair -43808 / +43808 in use at HI | `analysis/detail_values_hi.json`, guest RAM at the grid |
| Opponents at NORMAL | each of the nine accelerates at its MAP1B.DTR row's accel within 0.3 % (fitted 1496 .. 698 against 1500 .. 700 units/s2); the first reaches 14951 against its max_spd 15000 in 13.7 s | `analysis/pace_normal.json` |

Not measured (focus lost; both sessions used): the track and car screens' sounds were measured in session 2, but not
ESC on the name ring, ESC on MAIN (quit), PLAY AGAIN?; LOW and MID on the screen (their depths come from the HI race's
memory); ROOKIE and PRO at runtime (their pace comes from MAP1's files A and C, the NORMAL race confirming that the
opponents follow the file's rows); the race song with MUSIC OFF.

### Decisions

- **Sounds.** The measured mapping (`src/S1Sound.*`); every sound at its sample's own rate, centred, at the music's
  level (the shared Settings volume, squared like the music's). The remaster plays them at once (about 40 ms); the
  0.3 s in DOSBox is its own audio buffering. They are mixed on the music player's thread under the music, through a
  look-ahead peak limiter (the CD music and an effect at full scale would pass full scale; a signal within it is only
  delayed 2 ms). Only the S1 menu sessions run the effects (10 ms blocks); every other session's audio path is as before.
  Stand-ins: SPECIAL MODES leaves the pages like NORMAL GAME (MENU4: it leads to the time trial today; the original
  opens its page with MENU1, which increment 7 restores); VIEW RECORDS, NEW and RESUME do nothing yet and stay silent;
  a page that opens after a race sounds as a page that opens (unmeasured).
- **LAP NUMBER**: NORMAL GAME's stand-in (the quick race) takes it (the setup shows it as an info row; 25 is beyond the
  remaster's 1..20 choice); SPECIAL MODES' stand-in (the time trial) keeps its own laps, as the original's special modes
  run one lap whatever LAP NUMBER says. Records entry by 3-lap totals only: increment 5.
- **DIFFICULTY**: `--difficulty rookie|normal|pro` on the S1 races from the pages: the classic checkpoint clock takes its
  file's bonus (MAP1_drive.json, A 50 / B 40 / C 35 s); the remaster's racing-line AI takes the file's pace on its top
  speed and acceleration (ROOKIE 0.939 / 0.636, PRO 1.123 / 1.556 of NORMAL's: MAP1's files A and C over B, NORMAL
  confirmed at runtime), the acceleration only downwards (its launch, 12.5 m/s2, is already above the original's
  strongest opponent, PRO's 10.2 m/s2: PRO keeps it; a first try with 1.556 drove the AI cars to 19 m/s2). NORMAL
  changes nothing. The per-car rows, the catch-up, the brakes and the lap markers' pace:
  the original-AI content card (R11).
- **DETAIL**: LOW and MID draw to the original's 27808 units (108.6 m) along the view axis (`--view-distance`: track,
  props, cars, trees and grass are cut there, the sky shows beyond, as the original drops faces beyond its far depth);
  HI keeps the engine's full drawing (the default race unchanged). LOW's moving scenery: the remaster has none yet
  (MAPnDAT.DTR's ANIMATIONS are not exported), so LOW draws as MID until it arrives. The attract race (not started from
  the pages) keeps its drawing and NORMAL.
- **MUSIC**: as measured, the option does not stop a song already playing; OFF silences the music of every S1 session
  started after it (the menu's next session, the intro, the races from the pages) with `--music off`; the menu's sounds
  still play. The shared Settings' music choice is unchanged for the other games.
- **Punctuation** (cause above): `--letter-marks scale4x`, an explicit method of the new recipes (Real-ESRGAN v8, CPU
  v9; `frontend_methods.menu_letter_marks`, recorded in the pack manifest): the isolated small marks of the letter
  frames (8-connected glyph parts of at most 28 texels in a box of at most 7 x 5, away from the cube's rim: the full
  stop, the dots of : ; ! ?, quote ticks, the caret and the underscore's stub) are scale4x of their own texels over the
  selected method's enlargement of the blank cube; everything else as before. A preview on gen_v7b's own network output
  (`punct/fix_preview.png`): the rings are gone, the dots square as the original's.

### 2026-12-03 22:20-23:00: implementation, generation, first checks

- Code: `src/S1Sound.*` (the measured mapping, the SOUND_FX reader, the 8-bit decoding, the effects mixer, the peak
  limiter), `src/S1SoundPlay.*` (the pack's samples into the music player; `--s1-sound-test`), the music player's effects
  (`MusicOptions::effects`: 10 ms blocks, the effects and the limiter after the deck; offline rendering for
  `--audio-capture`), the front end's sound events (`Frontend::TakeSound`, `expect sound` in `--menu-test`) and the S1
  OPTIONS' session arguments (`Frontend::S1SessionArgs`), `--difficulty` (the classic clock's file, the AI's pace),
  `--view-distance` (`Renderer::SetViewDistance`, a per-pixel cut along the view axis in Scene.hlsl and Vegetation.hlsl),
  `--letter-marks` in `tools/s1_frontend.py`, recipes v8 / CPU v9 (`pin_inc3b_recipes.py`; v7 / CPU v8 byte-unchanged:
  b8ceb848... / the CPU v8 file untouched).
- Generation `gen_v8` (recipe v8 37bad6f3..., Real-ESRGAN, behind the gate, 228.7 s): against increment 2's gen_v7b,
  162 of the 164 payload files byte-identical (the 12 MAP1 files including the camera posts and the driving data, 150 of
  the 152 front-end files); changed only `frontend/S1FE_menu_hd.png` (29521 texels in 10 letter frames: ! " % ' . : ; ?
  ^ _, alpha unchanged) and the pack manifest (its `methods` gain `menu_letter_marks: scale4x`, its file list that image's
  hash); no file added or missing; the originals unchanged (51 files). Content receipt f1c7b83a....
- Native `test_s1_sound` 62/62. Python `test_s1_frontend`, `test_s1_generate`, `test_s1_upscaler`: 72 tests pass.
- Menu scripts against increment 3a's installed index: the new `s1_options.txt` 96/96 and the existing ones unchanged
  (s1_menu 89, s1_boot 42, s1_attract 37, selector 24, multiplayer 18).
- `--s1-sound-test` on gen_v8 with the user's CD image (track 03): every cue heard (-18 .. -8 dBFS over the song's -19 ..
  -13), centred, the song kept under them (x0.92 .. x1.10); a first run found one flat top where the limiter brought a
  peak exactly to full scale: the limiter now brings peaks over full scale to 0.98 (a signal within full scale is still
  untouched); 27/27 since.
- Headless race comparison (`compare_race.py`, `race2/`: MAP1, 3 laps, the original's test driver, the default
  opponents, 75 s): main 2b4257d's runtime and this one give byte-identical traces (the wall clock left out) and step
  logs, also with `--difficulty normal` (what the S1 pages pass with the defaults); PRO (bonus 35 s, opponents at 1.123 of
  the top speed) and ROOKIE (50 s, 0.939 / 0.636) differ as intended. The PRO run trips the existing sim-only body check
  once (the test driver slid wide at 277 km/h into an opponent, closing 13.5 m/s: that car's body 392 mm off its chassis
  for 4 frames, limit 250 mm): the classic contact's knock response, unchanged here; an open risk. A first try with
  PRO's acceleration factor (1.556) drove the AI to 19 m/s2 and tripped the same check: the factor now applies only
  downwards.

### 2026-12-03 23:00-23:06: development GPU checks (build 0944c83e..., staged with gen_v8 in `stage_dev`)

- Isolated installation `stage_dev`: 165 generated files installed byte-identical, `--install-check` lists the pack
  (the same summary as 3a) and the camera posts.
- `gpu_detail_dev`: MAP1 from the player's near chase view on the grid (frame 150), 1920x1080: MID and LOW are
  pixel-identical (both 108.6 m; LOW has no moving scenery to drop), HI differs in 91726 pixels: the far end of the start
  straight (the buildings and the road beyond 108.6 m) gives way to the sky at MID / LOW (`detail_compare.png` with the
  original's HI grid view under DOSBox). Peaks 2894 MiB, 53 C, 71 W.
- `gpu_punct_dev`: the OPTIONS page at 4:3 with lines 0, 1, 2 chosen: the dim face's full stop and colon are square dots
  (3a: rings), the bright ones square as the original's (`punct_compare.png`: 3a's frame, this one, the DOSBox frames).
- `gpu_video_dev`: the product path on the installed runtime with the user's CD image (cwd: the sc checkout), 17 s at
  60 frames per second with its sound rendered frame by frame (`--audio-capture`), cut to 15 s from the skip's fade and
  muxed (H.264 + AAC). `check_video_audio.py`: every scripted sound at its key (2 ms: the limiter's look-ahead), MENU2
  for the lines, MENU1 for OPTIONS and ESC, MENU3 for both values, MENU4 for NORMAL GAME; the key at the list's end, the
  setup page's keys and the selector's silent; peak 0.938, no full-scale sample; the MP4's audio stream 15.0 s,
  correlation 0.998 with the WAV's cut. Frames: the skip's fade, MAIN flying in with the logos, line changes, OPTIONS
  flying in, LOW DETAIL and LAP NUMBER: 5, back to MAIN, the pull-back and roll, LOADING "... 5 LAPS", the race on the
  grid with LAP 1/5, the lights and GO, the start straight cut at 108.6 m. Peaks 3685 MiB, 67 C, 149 W.

### 2026-12-03 22:58-23:09: regression 1

- `regress1` (`build_and_test_inc3b.py`, build inc3b_final d2faa4d4..., sources unchanged during the run): native
  test_classic_driving 320/320 (311 + 9: the difficulty files and the clock's bonus per file), test_frontend_pack 41/41,
  test_s1_intro 107/107, test_s1_attract 50/50, test_s1_menu 115/115 (107 + 8: DETAIL's view distance, DIFF.'s files),
  the new test_s1_sound 62/62; 361 Python tests (353 + 8: three letter-mark tests, two flow tests, three content
  sound tests), 0 skips, 1 failure: the synthetic `--s1-sound-test` (a stereo stand-in song near full scale) measured
  the cue's pan from the mix minus the song, where the limiter's gain on the song entered (left / right 1.115 for the
  first cue). The test now measures the pan on the cues rendered alone (a third offline player); the check itself is
  unchanged. Menu scripts: the installed index of 3a passes selector 24, s1_boot 42, s1_attract 37, s1_menu 89,
  s1_options 96 (new), multiplayer 18; the development-content scripts fail with the baseline's counts (content_index
  1, options_roundtrip 3, pause_results 7, quick_race_s1 19, rally_race 4, time_trial_s2 8, video_script 6, world_tour
  12); the emulated development index passes all but s1_boot, s1_attract, s1_menu and s1_options (they need the pack).

### 2026-12-03 23:10-23:25: regression 2 (final), staging, installed scripts, race comparison

- `regress2` (build inc3b_final, runtime 16c7685509755613397076fdead3f91e6ebf0cc92e5c640e8609de949b35fdb3; sources
  unchanged during the run): **PASS**. Native 320 / 41 / 107 / 50 / 115 and the new test_s1_sound 62, every check
  passing; 361 Python tests, 0 failures, 0 skips (TSE_S1_CONTENT = gen_v8: test_s1_attract's and test_s1_sound's content
  tests ran). Menu scripts as in regression 1 (3a's installed index: the S1 scripts, s1_options, selector and
  multiplayer pass; the development-content scripts fail with the baseline's counts; the emulated development index:
  all but the four S1 scripts that need the pack).
- Isolated installation `stage_inc3b` (gen_v8 with this runtime): 165 generated files installed byte-identical; the
  installed check as 3a's. `menus1`: installed index selector 24/24, s1_boot 42/42, s1_attract 37/37, s1_menu 89/89,
  s1_options 96/96, multiplayer 18/18, the development-content scripts with the baseline's counts; through the installed
  entry point selector, s1_boot, s1_attract, s1_menu and s1_options pass.
- `race3` (the final runtime): the default race byte-identical to main 2b4257d's (trace without the wall clock and
  step log, with and without `--difficulty normal`); PRO and ROOKIE differ (bonus 35 / 50 s, pace logged); PRO's body
  check as in race2 (open risk).
- Explicit CPU v9 dry run `gen_v9cpu` (recipe 445a8fe4..., 201.4 s, no GPU): PASS; the manifest records
  `menu_letter_marks: scale4x` with `cpu-bicubic-x4` for the rest; against the Real-ESRGAN gen_v7b, 139 of 164 files
  byte-identical, the 25 others exactly the upscaled ones (MAP1_hd.png, its materials and panes, the HD atlas, the 19
  HD pictures, the menu HD image) and the manifest; no file added or missing; the originals unchanged.

### 2026-12-03 23:16-23:42: the final GPU runs (runtime 16c76855..., the staged `stage_inc3b`)

- The gate in `tools/s1_upscaler.py` held them from 23:16 (another project's HyperRig.exe, then msedge.exe GPU processes
  as non-desktop jobs) until 23:32 (detail), 23:39 (punctuation) and 23:40 (video); 60 s retries, nothing bypassed.
  Meanwhile the development video was muxed again on the CPU from its recording; it was removed once the final run
  completed.
- `gpu_detail` and `gpu_punct`: pixel-identical to the development shots (deterministic `--frames` runs). Peaks 3926 MiB,
  57 C, 73 W; 2599 MiB, 53 C, 40 W.
- `gpu_video`: the milestone video `docs/videos/20261203_234020_s1_front_inc3b_sounds_options.mp4` (1920x1080, 60 fps,
  15.0 s, H.264 + AAC 48 kHz stereo; SHA256 61552dd8...). Its sound track is the development run's sample for sample
  (the same per-key matches, peak 0.938, no full-scale sample, the MP4's audio correlating 0.998 with the WAV's cut);
  frames `gpu_video/frame_*.png`, `contact_sheet.png`: the skip's fade, MAIN flying in with the logos, four line changes,
  OPTIONS flying in, LOW DETAIL and LAP NUMBER: 5, MAIN again, the pull-back and roll, the quick race's setup with
  "LAPS 5 (LAP NUMBER: SCREAMER OPTIONS)", LOADING, the grid with LAP 1/5, the lights and GO at LOW detail. Peaks 2950
  MiB, 57 C, 73 W.
- Evidence sheets (local): `punct_compare.png` (3a's frame with the rings, this one, the DOSBox frames, dim and bright),
  `detail_compare.png` (HI, MID, LOW and the original's HI grid view under DOSBox).
- The fresh game copies of both DOSBox sessions were deleted after the analysis.

### 2026-12-03/04: rework after the coordinator's review (blocks promotion)

- **The difficulty pace no longer embeds MAP1's data** (DISTRIBUTION_POLICY, reverse-engineered behaviour: per-track
  parameters are read from the user's files through the local generation). `tools/s1_drive_data.py` writes driving data
  version 4: `opponents`, per difficulty file A..E, the mean max_spd (m/s) and accel (m/s2) of the file's OPPONENTS rows
  and their count. The engine reads versions 3 and 4 (`ClassicDriveData::opponents`, empty from version 3);
  `ClassicDifficultyPace(data, file)` is the file's means over file B's; NORMAL, a missing file, version 3 data or
  implausible values give 1 / 1 (NORMAL's pace). The race keeps the rule: the acceleration only downwards, NORMAL
  untouched. The data-derived numbers left the source comments (they stay here and in the inventory as evidence). On
  the user's MAP1 the computed pace is the same as before (ROOKIE 0.939 / 0.636, PRO 1.123 / 1.556 of NORMAL's).
  Tests: `test_classic_driving` (an invented sidecar: files A..E 40 / 50 / 60 / 20 / 80 m/s, 3 / 4 / 6 / 1 / 8 m/s2;
  version 4 loading and its rejections; version 3 without opponents), `test_s1_drive_data` (invented OPPONENTS rows per
  file, their means, the rejections), `test_s1_generate` (the receipt check of the new field from invented difficulty
  files; version 3 or no opponents refused at generation).
- **The sound tables are invented.** `test_s1_frontend.py`'s synthetic MENU.DTR and `test_s1_sound.cpp`'s table had rows
  equal to the user's; both now have nine invented rows with their own volume, loop words, pitch and pan. The sound test
  (`--s1-sound-test`) checks each effect's left share against its own row's pan (the user's rows are centred: 0.5)
  instead of asserting centred.
- **DETAIL depths: behavioural constants of the original's engine.** Searched (`search_depths.py`, `search_depths2.py`,
  `search_depths.json`) in every extracted member of the user's archives (`work/extract`, 777 files with the game
  folder) as little-endian int16 / uint16 / int32 and their negatives, float32 / float64, big-endian int32, decimal, hex
  and metre text: the per-level table (-27808, -27808, -43808 as consecutive int32) is in the programs only (STARTH.EXE
  at 0xf89d8, STARTL.EXE at 0xf89d4); no data file holds it. Scattered single hits in MAP6's layout and geometry
  (MAP6.MMP, MAP6.UNR), one float in a packed archive and one in TABS\VIS.TAB are coincidences (no triple, other
  tracks, and MAP1, where the depths were measured, has none). They stay as documented behavioural constants
  (`src/S1Profile.h`, `s1detail`).
- **Housekeeping.** The staging folders that held extracted originals were deleted through the sc path:
  `gen_v8/.content.generate-lsvhb79t`, `gen_v9cpu/.content.generate-v29addt3`, and the new runs' own
  (`gen_v8b/.content.generate-fs_38_4x`, `gen_v9cpu2/.content.generate-fww7f_62`).
- **Recipes re-pinned** (no new revision; v1-v7 and CPU v1-v8 byte-unchanged): `s1_map1_realesrgan_v8.json`
  e5f89d48cff0f33dc597f01dc325f8bdfa143fc059b6394bbcbb9a324811d3c0, `s1_map1_cpu_v9.json`
  5cd98cdd576e2fb6a7c6716ce8be96c7f8e5ba3cd36033f542a7ea034936b23c (only `s1_drive_data.py` and `s1_generate.py`
  rehashed).
- **gen_v8b** (Real-ESRGAN v8, behind the GPU gate from 23:55, 235.1 s, receipt e7722ce8...): PASS. Against gen_v7b, 161
  of 164 payload files byte-identical; the three others exactly `MAP1_drive.json` (keys changed: `version` 3 -> 4 and the
  new `opponents`, five files), `frontend/S1FE_menu_hd.png` and `frontend/S1_frontend.json`; no file added or missing;
  the originals unchanged. Against the first gen_v8 only `MAP1_drive.json` and the two receipts differ.
- **gen_v9cpu2** (CPU v9 dry run, 171.0 s, no GPU): PASS; 138 of 164 identical to gen_v7b, the others the upscaled files,
  the manifest and `MAP1_drive.json` (byte-identical to gen_v8b's).
- **regress3** (the final build, runtime 454eb46a3c97384cd312a5e0182b444f1543a313940f6447af5c83d6e633f33c, content
  gen_v8b): PASS. Native: test_classic_driving 328/328 (320 + 8: the pace from an invented sidecar, version 4 loading and
  rejections), test_frontend_pack 41, test_s1_intro 107, test_s1_attract 50, test_s1_menu 115, test_s1_sound 62 (all 0
  failed). Python 363 tests, 0 failures, 0 errors, 0 skipped (361 + 2: version 4 opponents and their rejections). Menu
  scripts: the same results as regress2 on both indexes (the installed S1 scripts pass; the others at their known
  baselines).
- **stage_inc3b2** (the final runtime with gen_v8b in a fresh isolated installation): PASS; the installer read the
  version 4 driving data with the engine's reader (`version.json` driving_data `content/MAP1_drive.json`), 165 content
  files identical to the generation. **menus2** on it: selector 24, s1_boot 42, s1_attract 37, s1_menu 89, s1_options 96,
  0 failed.
- **race4** (headless, 75 s, MAP1; `before` = 2b4257d on the version 3 data, the 3b runs on the version 4 data unless
  noted): the default race and the S1 pages' defaults (`--difficulty normal`) byte-identical to before (trace without the
  wall clock 80b8afad..., step log d4415281...); the 3b runtime on the version 3 data: default identical, PRO at NORMAL's
  pace ("no opponents (version 3)") with only the bonus changing; PRO (bonus 35 s, 1.123 / 1.000) and ROOKIE (50 s,
  0.939 / 0.636) differ as intended, and every run of race4 is byte-identical to race3's same run (the data-driven pace
  reproduces the previous behaviour exactly). The script's status is FAIL only because the PRO run exits 1 on the existing
  sim-only body check (car 6 at 70.57 s, 4 of 45010 car-frames beyond 250 mm), exactly as in race3: the coordinator's
  separate follow-up.
- No menu or race visuals changed: no new video.
