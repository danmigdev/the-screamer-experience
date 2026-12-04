# S1-072 increment 2: the original attract cameras and the attract loop

Created 2026-12-03 19:04:23. Board card S1-072, increment 2 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc2` at `28d3ea7` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261203_inc2/` (local only). Builds on increment 1
([plan](20261203_171833_s1_front_inc1_selector_intro.md)) and increment 0's generation
([plan](20261203_131547_s1_front_inc0_assets.md)).

## Rules

- How the original's attract cameras behave (which post, when it cuts, the close-in, the lens, who is followed) comes
  from measurements of the original running under DOSBox (guest-memory reads during the attract race, screenshots of
  the DOSBox window only) and from the user's own data files (MAP1CAM.SPL, MAP1RPL.SPL). Never from the original's
  code; OpenScreamer is not used for any value here. The implementation is this project's own design.
- Original-derived data (the camera posts) is generated locally from the user's archives and never committed.
- Historical recipes stay byte-unchanged: new revisions Real-ESRGAN v7 / CPU v8. The MAP1 payload and the front-end pack
  must stay byte-identical to increment 0's `gen_v6`; only the new camera file and the receipts change.
- GPU jobs one at a time behind the gate in `tools/s1_upscaler.py`. CPU work BelowNormal, affinity 0xF0, `/MP4`.
- DOSBox: at most two short sessions, no keys unless DOSBox is already in front, never forcing focus; screenshots of
  the DOSBox window only while it is the foreground window.

## Measurements of the original (session 1, 2026-12-03 19:08, 235 s, no key sent)

Evidence: `sc/work/agent_s1_front/20261203_inc2/dosbox/` (local only): `measure_attract.py` (the session), `s1/`
(guest-memory logs, 470 screenshots of the DOSBox window, all taken while it was in front), `analyze*.py`,
`lens_check.py`. The fresh copy (no CHOICE.DAT) booted into an attract race on MAP1, went to the menu after the
credits, and after the idle time started the next attract on MAP2. Guest memory was read only.

What memory shows (identified by matching the user's MAP1CAM.SPL / MAP2CAM.SPL posts and the OPP grid in guest RAM):
nine camera records, one per opponent car (cars 0-8 on OPP splines 0-8), one "shown" camera, the rendered camera, and
the number of the followed car. The tenth car (OPP spline 9, the player's grid slot) drives but has no camera.

| Rule | Measured | Evidence |
|---|---|---|
| Each car's post | the CAM post nearest the car in plan (x, z): 96.8 % (MAP1) and 99.0 % (MAP2) of 38 439 car-frames; the rest within a few hundred units of the tie | analyze15 |
| Post height | the stored height including its last digit (602, not 600) | camera y at the post, analyze16 |
| Close-in codes | the last decimal digit of the post height: 0 never; 1 always; 2 while the car moves away from the post; 4 while it comes nearer. Code 0: camera on the post in 100 % of samples; code 1: off it 99.9 % | analyze15/16 |
| Close-in distance | 3D distance car-camera 1147-1161 when trailing a receding car, 1813-1833 when leading an approaching one: 1490 units from where the car is one 50 Hz step later (1490 +- 340 at 17 600 units/s); never past the post | analyze16, car 0 and 3 series |
| Camera aim | at the car's road point (yaw/pitch fields match the direction from the shown camera to the car within 0.01 rad) | angle fields at +0x24/+0x28 |
| Lens | the race projection: focal 256 px of the 640x400 frame, optical axis 260 lines down; the followed car's road point sits centred at 65 % of the height | lens_check.py on frames 8 and 27 |
| Car change | every 10.02 s of game time: first at 9.38 / 9.39 s after the cars set off (two attracts), then +10.02 s each (16 intervals) | follow word, analyze5 |
| Who next | the next car in grid order (cyclic over the nine filmed cars) whose post differs from the current car's post: 18 of 18 changes; car 9 never filmed | analyze14 |
| Hand-over | the picture keeps the previous car's shot until the next cut of that car's camera or of the new car's camera (0.03-3.08 s, 18 changes) | analyze19 + join table |
| Cuts | every post change of the shown camera is a cut: the rendered camera jumps with it (99 of 99) | analyze21 |
| Fly-across | a close-in start or stop at the same post makes the camera place jump; the rendered camera eases over it: the offset falls by 0.949-0.950 per 1/50 s (18 of 18) and ends after 0.6-1.4 s | analyze21 |
| First car | car 0 (pole position) from post 0 behind the grid | follow word, frames 3.5-7 s |
| Rotation | the boot attract of a fresh profile on MAP1, the next attract on MAP2 | post matching |
| Main-page idle | (phase 3 DAC recordings re-read) 29.8 / 29.85 s after the 1.6 s fade-in completes, then a 0.5 s linear fade to black, then the attract fades in (0.5 s) | palwatch_q1b, palwatch_q1c |

## Design

- **Content** (`tools/s1_cameras.py`, generation stage `cameras` after the five others): `MAP1_cameras.json` (format
  `tse-s1-cameras`, version 1): the attract posts (MAP1CAM.SPL) and the replay posts (MAP1RPL.SPL, for the end and replay
  cameras of increments 5-6), in the links' order, in engine metres (units / 256, exact), each with its number and
  close-in code. Recipes Real-ESRGAN v7 / CPU v8 (`work/agent_s1_front/20261203_inc2/pin_inc2_recipes.py`): the same nine
  archives (the splines are members of DATA/MAP1.DAT), `tools/s1_cameras.py` pinned, every tool rehashed; v6 / CPU v7 and
  older unchanged. `content.json` names it (`cameras`); `generation.json` records it (`cameras`: identity, counts, sources).
- **Installer and index** (`src/Installation.cpp`, `src/ContentIndex.*`): optional (older content stays installable);
  must be the track's `<stem>_cameras.json`, inventoried, read with the engine's own reader (`LoadS1CameraPosts`) and for
  the content's track; the version manifest names it (`cameras`), the generated index puts it in the track's set
  (`cameras`), `--install-check` prints its summary, the installed launch logs it. `ContentIndex::CamerasFor(track)`.
- **Attract cameras** (`src/S1Attract.*`, pure logic): each car's camera on its nearest post, closing in by the post's code
  to 1490 units from where the car is 1/50 s later (never past the post); the filmed car chosen every 10.02 s from 9.38 s
  (race clock) as the next of the nine filmed cars at another post; the picture handed over at the next cut of the old
  or new car's camera (ours: at the latest after 5 s); every post change a cut; a close-in start or stop at the same post
  a fly-across (the offset eases by 0.95 per 1/50 s). The engine camera keeps the original lens: focal 256 of the 400-line
  frame, the car's road point on the optical axis 65 % down, the vertical extent kept on any aspect (Hor+), the same
  projection as the classic race views (`ClassicChaseCamera::FovY / AxisRaise`).
- **Intro session** (`src/main.cpp`): `--s1-cameras FILE` (default: the content index's, else the file next to the
  track); after each scene update the director's shot is put into the scene (`ScreamerScene::SetCamera`), and every cut
  calls `Renderer::ResetHistory` (DLSS/TAA history and motion blur) through one shared function (`ApplyAttractShot`).
  Without posts the launch keeps increment 1's stand-in (`--camera chase --follow 9`). Headless: `--s1-intro --sim-only S
  --s1-attract-log FILE` runs the race and the cameras without window or GPU, through the same function, logs every frame
  and checks the rules.
- **Attract loop** (`src/Frontend.*`, `src/S1Profile.*`): Screamer 1's own profile `s1_profile.json` next to the settings
  (owner decision 5: fresh, never read from CHOICE.DAT) keeps the next attract's track number (1..6). SCREAMER and every
  idle return start the intro on the first installed S1 track at or after it, then move it on and save it; with MAP1
  alone every attract is on MAP1. The S1 main page counts idle time from when it opens (any input brings it back to the
  end of the fade-in); at 1.6 + 29.8 s it fades to black over 0.5 s (picture and music, `Frontend::S1PageLevel`), takes no
  input meanwhile, then launches the next attract with no loading screen in between. Other screens never time out.
- **Tests**: `tools/test_s1_attract.bat` (native: posts file, each rule on synthetic posts and cars, the lens, the
  rotation, the profile); `tools/test_s1_attract.py` (the headless run on generated content: TSE_S1_CONTENT);
  `tests/menu/s1_attract.txt` (idle return, fade, input, rotation, persistence; new menu-test verbs `tick`, `relaunch`,
  `expect s1-level`, `expect profile`); `tools/test_s1_front_flow.py` (rotation over three synthetic tracks, older content
  without posts); `tools/test_s1_cameras.py`; `tools/test_s1_generate.py` and `tools/test_installation.py` extended.

## Steps

- [x] 1. Read the inventory, increments 0-1, the policy; worktree, junctions, output folder.
- [x] 2. DOSBox session 1: the boot attract, the menu idle and the second attract, measured from guest memory.
- [x] 3. Analysis: the camera's state in memory, the followed car, cuts, close-in, lens, idle time, rotation.
- [x] 4. Content: `tools/s1_cameras.py`, the `cameras` stage, recipes v7 / CPU v8, installer and index.
- [x] 5. Engine: the attract camera director, its integration in the intro session (cuts reset the history), the S1
      profile with the attract rotation, the main page's idle return.
- [x] 6. Tests: native director test, menu script for the idle return and the rotation, content and recipe tests.
- [x] 7. Build; full regression; fresh generation behind the GPU gate with the payload comparison; staging.
- [x] 8. GPU: shots and the 15 s video, compared with the DOSBox captures.
- [x] 9. candidate.patch, files.txt, report.

## Log

### 2026-12-03 19:04

- Worktree `wt/s1-front-inc2` (detached at 28d3ea7) with junctions `game`, `third_party`, `work`.
- 19:08: DOSBox session 1 started (`work/agent_s1_front/20261203_inc2/dosbox/measure_attract.py`): no key sent, the
  boot attract, the menu idle and the second attract run by themselves; guest memory read at 60 Hz (the opponent and
  player records, the view words, the palette buffer, the clock), the whole data object at 10 Hz, the guest RAM every
  15 s; screenshots of the DOSBox client area only while it was the foreground window.
- 19:12: session 1 ended after 235 s (closed by the script): 13 220 memory rows, 2 350 data-object dumps, 470
  screenshots. DOSBox was the foreground window for the whole session (it came up in front by itself: focus was never
  requested); every screenshot is the DOSBox client area (PrintWindow) and shows the game only. The fresh game copy and
  the unused guest-RAM dumps were deleted after the analysis. One session was enough: the second was not used.

### 2026-12-03 19:12-19:40: analysis (results in "Measurements" above)

- The camera records were found by matching the user's CAM posts in guest memory; the followed-car word by its 10 s
  changes; the car of each camera record by the equidistance of its post changes; the shown and the rendered camera by
  comparing them with the cars' own cameras; the lens by projecting the cars' memory positions onto the screenshots.
- The original's DAC recordings of phase 3 were re-read for the idle time and the menu fade-out (29.8 / 29.85 s, 0.5 s).
  This session's 2 Hz screenshots alone gave about 28 s (a coarse bound); the DAC values are used.

### 2026-12-03 19:40-20:20: implementation, content, regression

- Engine, content tool, installer, index, front end and tests as in "Design". Recipes pinned by
  `work/agent_s1_front/20261203_inc2/pin_inc2_recipes.py` (43 pinned tools; v6 `a77dc13d...` and CPU v7 `2554243e...`
  unchanged). The first pin was replaced twice by this candidate's own later tool edits (`--replace`; final hashes in the
  20:15 entry below).
- First fresh generation `gen_v7` (Real-ESRGAN v7 of the second pin, behind the GPU gate, free at once, 267.7 s): the 163 files of
  increment 0's `gen_v6` other than the two receipts (the 11 MAP1 payload files and the 152 files of the front-end pack)
  are byte-identical; the only new file is `MAP1_cameras.json` (14 attract and 11 replay posts, sha256 947f472a...);
  `content.json` gains `cameras` (its `files` and `recipe` change), `generation.json` gains `cameras` (recipe, tools,
  stage imports and the file list change); originals (51 files) unchanged. Content receipt f6c45716....
- Headless attract run on it (`headless1`, 100 s): 40 cuts (31 post, 8 car), 8 changes of filmed car all on the 10.02 s
  grid (the 9.38 s slot passed: the engine's nine opponents all stood at one post then), 9 fly-acrosses, longest
  hand-over 2.13 s, 40 history resets, no picture jump without a cut, close-in distance 4.6-7.0 m, car 9 never filmed.
- Regression `regress2` (runtime 2dcf481d800976ca09300f94d111c4513002d50b9a0e229a91c00ace2da846b0): native 311/311
  (classic driving), 41/41 (front-end pack), 107/107 (S1 intro), 50/50 (attract cameras); 351 Python tests, 0 failures,
  0 skips (increment 1's 331 + 20: test_s1_cameras, test_s1_attract on gen_v7, installer, generation and flow tests).
- Isolated installation `stage_inc2` (gen_v7 with this runtime): staged, activated; `--install-check` prints the
  front-end pack and "MAP1: 14 attract posts (close in never 4, always 6, receding 2, approaching 2), 11 replay posts".
- Menu scripts (`menus2`): installed index: selector 24/24, s1_boot 41/41, s1_attract 37/37, multiplayer 18/18 pass; the
  eight development-content scripts fail as in the baseline (pause_results 7 instead of 5 failed checks and
  quick_race_s1 19 instead of 18: on this index SCREAMER opens the S1 intro, whose camera is now `static`, where these
  scripts expect a remaster race with `chase`). Emulated development index: every script passes except s1_boot and the
  new s1_attract, which need the front-end pack (as before). Installed entry point: selector, s1_boot, s1_attract pass.

### 2026-12-03 20:00-20:15: GPU runs (`render_inc2.py` behind `wait_gpu.py`; the gate was free each time)

- Peaks 3124 MiB VRAM, 63 C, 82 W. The GPU runs logged the same cuts as the headless run, to the frame (2.27, 5.83,
  7.68, 10.65, 14.17, 17.52, 19.92, 21.38 s), each with "DLSS/TAA history reset".
- `gpu_shots/compare_dosbox_engine.png`: session 1's DOSBox frames beside the engine's 4:3 shots at the same race clock
  (0.78, 4.27, 10.28, 12.28 s): the same posts and framings (post 0 beside the grid with the grandstand and the
  billboard, post 10 looking back down the start straight, the close-in behind the filmed car in the same street, post 11
  down the avenue) with the car on the 65 % line. The engine's cars keep their own pace and colours, so the shots differ
  in which car is where. At 4:3 the engine shows 92 degrees across where the original's 640x400 frame (non-square pixels
  on a 4:3 screen) showed 103: the vertical extent is kept (as the classic race views), so cars look about 1.2x wider.
- `gpu_shots/cut_*`, `gpu_video/cuts/cuts_found.png` (each cut found in the video by the largest frame change): the first
  frame after every cut shows no trace of the previous shot (no ghost, no smear) at 16:9.
- `gpu_loop`: selector, SCREAMER, the skip at 2.57 s, the S1 page left alone, "[s1] main page idle for 31.4 s: back to
  the attract race", the second intro session on MAP1 (the rotation's counter at 2: MAP1 alone), its camera exactly on
  post 10 at the screenshot.
- Video `docs/videos/20261203_200418_s1_front_inc2_attract_cameras.mp4` (1920x1080, 60 fps, 900 frames, 15.0 s): the
  intro of the installed exe from intro time 6.5 s (race 6.0-21.0 s, recorded 22 s from the start and cut with ffmpeg):
  a fly-across at post 1 (the camera leaves the post for the receding car), cuts at 7.68 (post 2, closing in), 10.65
  (post 11, far), 14.17 (post 3 in the tunnel), 17.52 (post 4), a fly-across back to post 4 as the car passes, the 10 s
  rule choosing car 1 at 19.40 and its cut at 19.92 (the white car at post 13). Key frames `gpu_video/frame_*.png`,
  `gpu_video/contact_sheet.png`; the frames around every cut `gpu_video/cuts/`.

### 2026-12-03 20:10-20:40: reversed-track member names, final generation and regression

- `tools/s1_cameras.py`: a reversed track's archive (MAPnI) names its camera splines after the forward track
  (`MAP1I/MAP1CAM.SPL`, checked on the user's extraction: 14 + 11 posts); the tool now reads them so (test added).
  Final pin: Real-ESRGAN v7 `b8ceb848446cfb6b76bce60ad38853cc9e11b8cfec1caf18debd62f93fd962bc`, CPU v8
  `22b9d857cb8ca129c388d2eb9d5b08ee7c3173f0a6d6b818c9e7b4da21a98324`.
- Final generation `gen_v7b` (behind the gate, free at once, 246.1 s): the same result as `gen_v7`: 163 files of
  `gen_v6` byte-identical (11 MAP1 payload, 152 front-end pack), the front-end manifest identical, the only new file
  `MAP1_cameras.json` with the same bytes as before (947f472a...), originals unchanged; content receipt ca138711....
  The GPU evidence above was made with the same camera file.
- Final regression `regress3` (full build, runtime b1d49432d587e3de440af66b16db1be27d6648d1fafa474fee230aac0a1e37f5;
  the C++ sources are those of the GPU runs' build 2dcf481d..., MSVC builds are not bit-identical): native 311/311,
  41/41, 107/107, 50/50; 352 Python tests (the reversed-track test added), 0 failures, 0 skips; sources unchanged during
  the run. Isolated installation `stage_inc2b` (gen_v7b): staged, activated, checked (front-end pack and camera posts).
  Menu scripts (`menus3`): the same results as `menus2` on the installed index, the emulated development index and the
  installed entry point.
- GPU confirmation on the final build (`gpu_loop_final`, stage_inc2b): the idle return and the second attract as before;
  its screenshot differs from the earlier build's by 0.01 / 255 on average (the same picture).

## Open points

- The engine's racing-line AI keeps its own pace (R11): at 9.38 s its nine opponents still stand at one post, so the
  first change of filmed car comes at 19.40 s (the original's pack had spread over three posts). The rules are the
  original's; the race is not.
- The hand-over limit of 5 s and the fly-across's end below 1 cm are ours (the original snaps after 0.6-1.4 s).
- The sky panorama shows light vertical streaks near the top of the picture when a low post looks up at a car (the
  original lens keeps the car 65 % down, so more sky is seen); the sky's own rendering, not the cameras.
- The replay posts (RPL) are in the content for the end and replay cameras of increments 5-6; unused yet.
- Reversed tracks (MAPnI) carry their own camera splines (named after the forward track); `tools/s1_cameras.py` reads
  them, and their content card will generate them with the rest of those tracks. Tracks 2-6 likewise (the tool reads
  all six; only MAP1 is generated and installed, so the rotation shows MAP1 alone for now).
- The DOSBox measurements cover two attract races (MAP1, MAP2): 18 changes of filmed car, 99 cuts, 18 fly-acrosses. The
  idle return's 29.8 s rests on two DAC recordings of phase 3 (and two coarser phase 3 values of 28.9 and 29.5 s).
