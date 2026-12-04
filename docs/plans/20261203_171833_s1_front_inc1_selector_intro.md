# S1-072 increment 1: the game selector and the S1 boot with the original intro

Created 2026-12-03 17:18:33. Board cards S1-072 (parent) and S1-071, increment 1 of
[the flow inventory](../S1_ORIGINAL_FLOW_INVENTORY.md#5-proposed-delivery-order-small-runnable-increments).
Detached worktree `wt/s1-front-inc1` at `628cd2e` (uncommitted; the main session promotes it). Evidence, scripts and
logs: `sc/work/agent_s1_front/20261203_inc1/` (local only). Builds on increment 0's pack
([plan](20261203_131547_s1_front_inc0_assets.md)).

## Rules

- Behaviour, timings and layouts come from measurements of the original (DOSBox screenshots and palette recordings),
  never from its code; OpenScreamer is not used for any value here. The implementation is this project's own design.
- Every word, logo and font on screen is read from the user's local pack at run time (ATTR.TXT, MENU.TXT, LOGOH.SPR,
  MENUH.SPR, ATTRH.FNT, MENUH.FNT, the palettes). Code, tests and fixtures carry none of them (synthetic fixtures).
- Every screen runs on the GPU path: the attract race is the engine's race scene; logos, credits and the placeholder page
  are overlay triangles from the HD atlas; fades are a display-space multiply of the final image.
- Screamer 1995 first: Screamer 2 and Rally are frozen (greyed in the selector); World keeps its current menu; no
  multiplayer work (its existing screen only moves inside World's menu, as owner decision 8 asks).
- CPU only until the coordinator hands over the GPU (BelowNormal, affinity 0xF0, `/MP4`).

## Design

- **Selector** (`src/Frontend.cpp` title screen): SCREAMER (1995) / SCREAMER 2 (1996, greyed, frozen) / SCREAMER
  RALLY (1997, greyed, frozen) / SCREAMER WORLD (its current menu, now with the MULTIPLAYER entry inside it) / SETTINGS
  (the shared modern options pages) / QUIT. The selector has no multiplayer entry (decision 8). ESC focuses QUIT.
- **SCREAMER** launches the S1 intro session (`kind s1intro`): the first S1 track (MAP1) as an AI race with no player,
  the track's own sky and weather, no HUD, the quality preset's RT and post effects, the classic chase view of the last
  car on the grid (the attract cameras of the original posts are increment 2; see the GPU log below), the title song
  slot (CD track 02). Without the front-end pack (old
  content) SCREAMER keeps the remaster's S1 page, as before.
- **Intro timeline** (`src/S1Intro.*`, pure logic): credit blocks from the user's ATTR.TXT ('#' separated), the logo
  of each of the first three blocks, fades, the race start, the skip and the end. **Intro overlay** (`src/S1FrontView.*`):
  merges the pack's HD atlas and palette ramps into the overlay texture, draws the logos and credit lines in the 4:3
  layout frame scaled by the display height, centred, with the SCREAMER band's speed lines extended to the real screen
  edges and every slide starting at a real screen edge (owner decision 2).
- **Fades** (`Renderer::SetDisplayFade`): after the overlay, a display-space multiply of the whole frame (overlay
  included) by the picture level, as the original's palette fades. The music follows the same level (`--music-slot`,
  `MusicPlayer::SetFade`).
- **Skip**: ESC, ENTER, SPACE or a pad button fade picture and music out over 1 s, then the S1 main page opens.
- **Placeholder S1 main page** (`ScreenId::S1Main`): the MENU1H picture full screen with its side extensions, the two
  SCREAMER logo sprites at rest, the five items of the user's MENU.TXT as flat text at the cube rows (the 3D letter-cube
  scene is increment 3), fading in over 1.6 s, the menu song slot (CD track 03). Interim routes so the product keeps
  its S1 races: the first item opens the remaster's S1 QUICK RACE setup, the third its TIME TRIAL; the others wait for
  their increments. ESC returns to the selector (the original quits to DOS here).
- **Music without the CD image**: owner decision 3 asks for the original FM music (MUSIC.DAT); that player is
  increment 10. Until then the S1 sessions play the CD tracks when the image is there and follow the shared music
  setting otherwise (new songs or silence). Recorded as an open point.

## Measurements of the original (all from local DOSBox evidence, `sc/work/agent_s1_runtime/20261202_2345/`)

Coordinates are the H set's 640x400 frame. Screenshots are 1280x960 (x2, rows x2.4), point-sampled back to 640x400 and
matched against the pack's own sprites and glyphs with masked normalised cross-correlation
(`work/agent_s1_front/20261203_inc1/measure/match.py`, scores 0.93-0.99 at rest).

| Value | Measured | Evidence |
|---|---|---|
| Virgin logo at rest | drawn at (218, 8), 200x240 | nav_00_intro, intro_noinput_01, q1d t033/t034, q1l t036 |
| Graffiti logo at rest | drawn at (85, 57), 466x188 | intro_noinput_02, q1d t039-t041, q1l t042 |
| SCREAMER logo at rest | drawn at (-2, 8), 640x114 | intro_noinput_03, q1d t044 |
| Logo rule | x = (640 - w) / 2 - 2 (centre at 318) | the three above |
| Credit line rows | y = 40 x (line index in its block); '*' lines are comments | block 0: line 7 at y 280; block 1: lines 0 and 6 at 0 and 240; block 2: lines 8 and 9 at 320 and 360 |
| Credit line centring | centred on x = 320 (+-0.5) | the same five lines |
| Credit colour | ATTRH font through palette ramp 2 of the track palette (mean error 3-5 / 255) | ramp_fit.py on three lines |
| Attract fade-in | 0.47-0.49 s, linear in palette level | palette DAC: q1l 33.63-34.13 s, q1b 33.67-34.14 s |
| Skip fade (ESC in the attract) | 0.95-1.0 s, linear, to black | palette DAC: q1d 0.29-1.19 s, q1b 0.27-1.27 s, q1l 0.3-1.3 s |
| End of the credits | fade-out 1.0 s, 95.73 s after the attract fade-in started | palette DAC: q1b start 33.63 s + q1c end 66.12 s (wall clock) |
| Block period | 5.04 s = 95.73 s / 19 blocks; block k starts at 5.04 k after the fade-in starts | the above; q1d series |
| Credit lines slide in | from the right edge, cubic ease-out over 1.63 s from the block start (rms 7 px over 5 points) | q1d t033, t038, t039, t044; q1l t039; slide_fit.py |
| Credit lines slide out | to the left edge, quadratic ease-in over 0.70 s from block start + 3.47 s (the two points give 3.45 and 3.49) | q1d t037 (block 0's line, its last letter at x 0-12), t042 (block 1's longer line at x -149) |
| Virgin logo | already at rest when the picture fades in; leaves with block 0 | q1d t033 (0.14 s), t037 |
| Graffiti logo | slides in from the left, cubic ease-out 1.2 s from block start - 0.31 s; leaves with block 1 (its right edge at x 112 at 9.14 s) | q1d t038 (-158 px), q1l t039 (-56 px), q1d t042 |
| SCREAMER logo | slides in from the left, cubic ease-out 2.05 s from block start - 0.27 s; stays to the end | q1d t043 (-378 px), t044 (-28 px), intro_noinput_04-06 |
| Menu fade-in after the intro | 1.56-1.6 s after 0.4-0.5 s of black | palette DAC q1d, q1b, q1l |
| Main page logos | MENUH.SPR/15 at (86, 0), MENUH.SPR/14 band at (0, 32) | nav_01_main_menu |
| Main page rows | centres at y 142, 192, 240, 288, 337; about 40 px per letter cube | nav_01_main_menu |

Not re-measured here (inventory behaviour): the cars set off when the picture is fully up (I1).

The one DOSBox session allowed for new captures (high-rate capture of the boot intro, no keys sent, muted, GDI
output, only the DOSBox window with PrintWindow while it was foreground) ran at about 17:24 for 80 s: DOSBox never
became the foreground window (the owner's foreground lock), so nothing was captured and focus was not forced. The
fits above use the existing 1 s and 3 s series (`measure/slide_fit.py`: cubic ease-out fits the five slide-in
points with 7 px rms; the original may advance its slides per frame, so a recording's frame rate matters).

## Steps

- [x] 1. Read the inventory, increment 0, the policy; set up the worktree and the output folder.
- [x] 2. Measure the intro layout and timeline on the existing DOSBox evidence.
- [x] 3. Timeline (S1Intro), overlay (S1FrontView), fades (Renderer), music hooks, selector and S1 page (Frontend),
      sessions (main.cpp).
- [x] 4. Tests: native timeline test; menu tests (selector, S1 flow, ESC back); Python flow test on a synthetic pack.
- [x] 5. CPU overlay previews at 16:9, 16:10, 21:9 and 4:3; inspect against the DOSBox captures.
- [x] 6. Build; full regression; candidate.patch, files.txt.
- [x] 7. GPU steps (`work/agent_s1_front/20261203_inc1/gpu_steps.py`): shots, comparison with nav_00_intro in the
      centre 4:3 region, the selector flow, the S1 page, the 15 s video.

## Log

### 2026-12-03 17:18-18:30

- Worktree and junctions made; measurements above. The capture script and its log are in
  `work/agent_s1_front/20261203_inc1/dosbox/`; its fresh game copy was deleted after the session.

### 2026-12-03 18:30-19:30: implementation and CPU verification

- `src/S1Intro.*` (pure): the timeline above, the 640x400 frame on a display (`S1Frame`) and the slide geometry
  (credit lines in from the right screen edge and out past the left one, moving together; logos in from and out
  to the left edge; the SCREAMER band moves with its extensions). `src/S1FrontView.*`: merges the pack's HD atlas,
  the bands' edge strips, the palette ramps and (for the page) MENU1H with its extension into the overlay texture;
  draws the intro and the placeholder page; `--s1-intro-preview DIR` writes CPU previews.
- Band extensions: a row of LOGOH.SPR/2 or MENUH.SPR/14 continues to the screen edge when both edge columns show a
  line (light or dark) there and the line borders transparency in at least one of them; the big letters' own dark
  slices (bordered by orange on both sides) do not continue. Checked on the edge columns of both sprites.
- `Renderer::SetDisplayFade`: after the overlay, a black quad of opacity 1 - level with the HUD pipeline (back buffer
  values are display-space, so the frame including the overlay is multiplied by the level, as a palette fade).
- Music: `--music-slot title|menu|mapN` (the intro plays the title song over MAP1, the S1 page the menu song) and
  `MusicPlayer::SetFade` (the song follows the picture's fades).
- Frontend: the selector rows; `ScreenId::S1Main` (no wrap, as the original lists); SCREAMER launches `s1intro`
  (`--track MAP1 --s1-intro --no-hud --camera chase --follow 9 --music-slot title` + the quality preset; first the
  remaster's trackside camera, see the GPU log); the intro's end or
  skip opens the S1 page session (static scene, menu song); a race started from the S1 page returns to it; ESC on
  it returns to the selector (focus on SCREAMER). World's menu gains MULTIPLAYER (it left the selector). Content
  without the pack: SCREAMER opens the remaster's S1 page as before.
- main.cpp: `--s1-intro` (the intro over the AI race of `--track`; also usable alone), skip keys ESC / ENTER /
  SPACE / pad A, B, Start (and recording-script actions), race clock held until the picture is up, a camera jump
  over 25 m resets the DLSS history, the session ends black into the S1 page. No change to the race or arcade
  paths; `ParseArgs` takes the two new flags before its long chain (MSVC nesting limit C1061).
- Tests: `tools/test_s1_intro.bat` 107 checks (parsing, fades, race start, 19 blocks in order and timing, the slide
  offsets against the DOSBox points, logos, skip during the fade-in / credits / end fade, the frame and slide
  geometry at 4:3, 16:9, 21:9). `tools/test_s1_front_flow.py` (synthetic pack and index): `tests/menu/selector.txt`,
  `tests/menu/s1_boot.txt`, the no-pack fallback, the previews. Menu scripts check the S1 page by row keys: no
  original word in any fixture. `--menu-test` gained `select KEY`, `select-label LABEL`, `expect key`, `expect
  enabled`, `expect no-key`, `expect backdrop`, `expect no-backdrop`. The older dev-index scripts that went through
  Screamer 2, Rally, MULTIPLAYER or OPTIONS were moved to the new paths (World, SETTINGS).
- CPU previews from the real pack (`work/agent_s1_front/20261203_inc1/preview2`, `check_previews.py`): the matcher
  that measured the original finds every logo and credit line of our 4:3 renders at exactly the original's
  positions (8 of 8, 0 units off); 50/50 blends with nav_00_intro, intro_noinput_02 and _03 show no doubling.

### 2026-12-03 19:30-20:30: regression, staging, GPU steps prepared

- Regression `work/agent_s1_front/20261203_inc1/regress1` (build s1front_inc1, runtime
  33f0c23c8934bb5817663cbb8f3e4527a22767d34416c01fc980cef467386cf8): 331 Python tests (increment 0's 327 + the 4 of
  test_s1_front_flow), native 266/266 (classic driving), 41/41 (front-end pack), 107/107 (S1 intro); all pass,
  sources unchanged during the run. No change to the race, driving or arcade code.
- Menu scripts (`devindex/results.json`): against an emulation of the old 50-track development index (empty
  placeholder files at its paths, one synthetic leg per route) every script passes except s1_boot, which needs a
  pack and passes on the real and the synthetic one; against the installed MAP1 index selector, s1_boot and
  multiplayer pass (the others need the development content). Through the installed entry point (the launcher
  passes its index): selector 24/24, s1_boot 41/41; the intro previews 60/60.
- Isolated installation `stage_inc1` (increment 0's gen_v6 content with this runtime): staged, activated,
  `--install-check` lists the front-end pack.
- Colour note: the DOSBox captures were taken with `output=overlay` (a YUV overlay): saturated colours shift (the
  Virgin red shows 245/38/13 there, while the recorded DAC holds 57/4/4 = 231/16/16, exactly the pack's colour). The
  captures are reliable for positions and timings, not for exact saturated colours.
- GPU steps scripted, not run (the GPU belongs to candidate c7): `gpu_steps.py` runs, each behind `wait_gpu.py`,
  `render_intro.py shots | flow | page | video` and `compare_nav00.py` (positions in the centre 4:3 region against
  nav_00_intro.png, side-by-side and blend images).

### 2026-12-03 18:46-19:00: GPU runs (GPU handed over after c7)

- Every run waited on the gate (`wait_gpu.py`); it was free each time (desktop contexts only). Peaks: 2979 MiB
  VRAM, 57 C, 88 W.
- First shots (build 33f0c23c..., `gpu_shots_build1`): the overlay, the fades and the 21:9 band were right, but the
  remaster's trackside camera (a spot every 160 m ahead, looking back at car 0) put the car 120-150 m away, behind
  the centred logos: at 2 s and 7 s the road was empty. Changed the intro's camera to the classic chase view of the
  last car on the grid (`--camera chase --follow 9`): the pack stays in the picture around the logos, as in the
  original's attract shots, until the original's posts (increment 2). One line in `Frontend::BuildS1Intro`, the
  menu script and the render script follow.
- Rebuilt and rerun the regression (`regress2`, runtime 1e6ca73062af3c6aa5319b49915db02e4b5dc501530e1b71182a32a5906209a1):
  331 Python tests, native 266/266, 41/41, 107/107; selector 24/24 and s1_boot 42/42 on the installed index. Restaged
  `stage_inc1` with it.
- Final GPU runs (`gpu_shots`, `gpu_flow`, `gpu_page`, `gpu_video`):
  - comparison with nav_00_intro.png (`gpu_shots/compare_nav00.json`): in the 4:3 shot and in the centre 4:3 region
    of the 16:9 shot, the Virgin logo at (218, 8) as measured (NCC 0.988) and the first credit line at (224, 280)
    against the measured (223, 280) (NCC 0.888, a car right behind it); the logo's red is the pack's 235/17/15 in
    both (the overlay is drawn after tone mapping and post);
  - fade: the frame at 0.25 s is at 0.500 of the 2 s frame (logo field ratio), as the 0.5 s linear fade-in;
  - 21:9 at 13 s: the band's speed lines reach both screen edges; the shot is close to the original's capture of
    the same block (a car from behind in the same street);
  - flow: selector, the intro session, the skip at 2.57 s, the S1 page session, ESC, the selector again (four
    sessions in order; end screenshot with SCREAMER focused, Screamer 2 and Rally greyed);
  - S1 page after its 1.6 s fade-in: picture with side extensions, both logos, the items, the hint;
  - video `docs/videos/20261203_185504_s1_front_inc1_selector_intro.mp4` (900 frames, 1920x1080, 60 fps): the
    selector, SCREAMER, the intro over the race (Virgin, Graffiti sliding in from the real left edge and leaving
    past it, the SCREAMER band with its extensions, the credits), the skip at 11.57 s with its 1 s fade, the S1 page
    fading in. Key frames in `gpu_video/frame_*.png` and `gpu_video/contact_sheet.png`.
