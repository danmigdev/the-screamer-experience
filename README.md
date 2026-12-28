# The Screamer Experience

**Screamer (1995), preserved entirely and running on a modern engine.**

The Screamer Experience brings the whole of Screamer (Graffiti / Virgin Interactive, 1995) to a
Direct3D 12 engine with ray tracing, DLSS and HD content: the intro and the attract race, the
original 3D letter menus, every game mode, the HUD, the end screens, the records and the replays.
The original's structure, flow, timing and rules stay as they were, measured on the original game
and reproduced; the engine changes how it looks and runs, never what it is.

It runs on **your own copy of the game**. No game files are in this repository: the HD textures,
models, sounds and every other game-derived piece are generated locally on your machine from your
own original files.

| | |
|---|---|
| ![The start lights and the original HUD](docs/images/race_start.jpg) | ![The end of a race](docs/images/race_finish.jpg) |
| ![ENTER YOUR NAME](docs/images/name_ring.jpg) | ![TRACK SELECTION](docs/images/track_selection.jpg) |
| ![CAR SELECTION with the HD race car](docs/images/car_selection.jpg) | ![The replay on the trackside cameras](docs/images/replay.jpg) |

## Status

Screamer (1995) comes first. This branch supports all seven cars on all six circuits in both
directions. It includes the game selector, the intro and attract race, the original menus
with their sounds and options, and name, track and car selection. NORMAL GAME includes
the original start lights, HUD, end screen and PLAY AGAIN? prompt. You can also watch
replays, browse VIEW RECORDS and race in TIME ATTACK.

Freshly generated content gives each of the six standard cars an automatic and a manual
entry with different paint. Win the final championship league to unlock the Bullet.
Race effects and commentary use your locally generated samples. SPEECH turns the
commentator on or off. Press **P** during a single-player race to pause and open the
stereo. Select with Left and Right, activate with Enter, and adjust levels with Up
and Down. MODE cycles between CD, effects with speech, and FM. Esc or P resumes.
The three levels are saved in the Screamer profile. The original engine mix is the
default. See [race audio](docs/S1_RACE_AUDIO.md) for the optional enhanced mix and
the remaining differences. The
[Screamer 1 flow inventory](docs/S1_ORIGINAL_FLOW_INVENTORY.md) lists every screen and mode of the
original with its status here.

**Frozen:** Screamer 2, Screamer Rally and SCREAMER WORLD wait
until Screamer (1995) is complete. Their code is kept, but they are not being developed, and the
game selector shows them greyed out (see [frozen work](#frozen-work)).

The roadmap and the work in progress are on the
[project board](https://github.com/users/danmigdev/projects/3) and in the
[issues](https://github.com/danmigdev/the-screamer-experience/issues).

## What runs today

### Destruction

Choose **DESTRUCTION** in the game selector after installing the car roster. This optional
single-player mode uses the cars from your local installation and five original venues.
It has its own results. Classic championships, unlocks, lap records, ghosts and replays
stay separate.

- **Free for all** starts every driver facing the centre. Try Open Stadium for a clear
  view, Dockyard for cover or Quarry Bowl for a downhill run. Keep your car running
  until everyone else is out. A simultaneous final knockout is a draw.
- **Playoffs** pairs drivers for elimination duels. Byes show in the draw. Each duel
  starts with fresh cars. Knock out your rival to advance immediately. If both cars
  are running after five minutes, the lower damage percentage on the HUD wins.
  Equal percentages or a double knockout mean a rematch. You can follow the draw
  after elimination.
- **Combat circuits** run on The Crossing and Split Run. Follow both loops in
  order on The Crossing. Either branch at the fork counts on Split Run. The
  default rule adds ten seconds to your time if you finish without a knockout.
  Choose **1 KO TO WIN** for a stricter race where nobody wins if no finisher
  scores a knockout.
  A lone survivor must still finish. The remaining drivers have 30 seconds from
  the first finish, within an overall limit of two minutes per lap.

Choose **RANDOM** under **TIME OF DAY** to vary the lighting between matches.
Restarting from pause keeps the same light. Hold Accelerate at the red lights to
rev in neutral. The cars stay on the grid until green.

Use the configured acceleration, brake and steering controls. Hold the brake through
a stop to reverse. **C** or the left shoulder button changes view. **Esc** or
**Start** opens the pause menu. After elimination, **Tab** or the right shoulder
button switches to another surviving driver. At the result, press **Enter** or
**A** to continue, **Q** or **B** for the menu.

A hard hit can end a match in one blow. Side impacts cost more than a glancing blow
to the nose. Steering and drive weaken as the car takes damage. Stopping, spinning
or getting blocked does not eliminate a driver. A push can earn a knockout if the
victim crashes into a wall or another car within 1.5 seconds.

Detached rims, mirrors and panels bounce off the scenery, the cars and each
other. A heavy piece can knock a car off line. Small trim deflects without
steering the car. A strike by loose debris cannot earn a second knockout.

### The game selector

`tse.exe` opens the game selector over a slow orbit of a car racing on a track (or a static
backdrop) with SCREAMER (1995), DESTRUCTION, SCREAMER 2 (1996), SCREAMER RALLY (1997), SCREAMER WORLD (2027),
MULTIPLAYER, SETTINGS and QUIT. Screamer 2, Screamer Rally and Screamer World are frozen: they are shown greyed
and cannot be selected. SETTINGS covers graphics (quality preset, upscaling with DLSS, vsync,
display), HUD and camera, time of day and weather, assists, controls, audio and the menu backdrop.

Open **SETTINGS > CONTROLS** to change acceleration, braking, left, right and the two
gear controls. Select an action, then press a key or pad button, squeeze a trigger or move
a stick past halfway. Esc cancels. Reusing a primary input swaps the two assignments.
Reserved shortcuts and conflicts with a second key or button are rejected. Replacing a
default input removes its alternative on that device. **Restore defaults** resets all
six actions and the pad dead zone. The menus keep their usual controls.

Press **Pause/Break** to open shared **Settings** from a menu or race. Press it
again to return. A single-player race waits while Settings is open. An online race
continues for everyone.

In the Screamer menus, point and click to select a row or cycle a setting. Click
an initial, then a letter on the ring or a turn arrow. Use the side arrows to
choose a track and car, then **Next** or **Start**. The **Back** arrow and a
right click both go back one step.

**Pad deadzone** ignores movement near the centre of either stick. Classic driving then
checks its own dead band on the remaining raw positions. Arcade driving rescales the
remaining travel before applying its steering curve. This slider leaves keys and triggers
unchanged.

In the game selector, open **SETTINGS > ASSISTS** to enable steering or braking help for
Screamer 1 races. Both start off. Steering help nudges the car toward the racing line when
you ease off the steering. Braking help lifts the accelerator and brakes lightly for bends.
Steer against a correction or press the brake to take over that control.

### Screamer (1995), as the original

SCREAMER boots like the original game. Its screens follow the original as measured on it, drawn by
the engine in HD and widescreen:

- **Intro.** The Virgin, Graffiti and SCREAMER logos and the credits of your own copy slide over an
  attract race of the AI cars, filmed from the track's trackside cameras, with the title song. Esc,
  Enter, Space or a pad button fade it out to the main page.
- **Main page.** The original letter-cube menu with its sounds and its song: NORMAL GAME,
  CHAMPIONSHIP, SPECIAL MODES, NETWORK GAME and OPTIONS. Left alone for 30 seconds it goes back to
  the intro; Esc goes back to the game selector.
- **NORMAL GAME.** ENTER YOUR NAME, TRACK SELECTION, CAR SELECTION (with the HD race cars) and
  LOADING, then the race against nine opponents from the back of the grid, with the original start
  lights, race HUD and checkpoint clock. The end screen shows the position and the total time (or
  TIME OVER); a finished race is then shown again as a replay on the trackside cameras, and PLAY
  AGAIN? asks whether to run the same race again or go back to the main page. From the starting
  grid onwards, press **Esc** to pause. Choose **Seat and mirrors** to adjust your view or
  **Restart or exit** to open PLAY AGAIN?. Press **C** while driving to cycle cameras.
- **Records.** A finished race enters its best lap, and in a 3-lap race its total, into the track's
  tables (five best totals and five best laps, each with its 3-letter name). A total keeps its
  replay, marked R. BEST LAP in the race starts at the track's lap record: the record to beat.
- **SPECIAL MODES.** Each challenge lasts one lap. In TIME ATTACK, **NEW** starts solo.
  Finishing replaces the saved ghost for that layout, even if your lap was slower.
  **RESUME** races the saved ghost if available and replaces it only if you beat it.
  After saving a lap, choose **YES** at PLAY AGAIN? to start alongside its ghost in
  the other grid spot. It looks like a solid car, but you can drive through it.
  In CONE CARNAGE, hit cones to earn more time. In SLALOM, drive through the gates.
  Neither mode saves a ghost.
- **OPTIONS.** DETAIL controls draw distance and moving scenery. The other options are
  DIFFICULTY, LAP NUMBER, SPEECH, MUSIC and VIEW RECORDS.
  The records list covers the forward circuits. Enter on a total marked R plays its replay.
- **CHAMPIONSHIP** lets you start a career or resume a saved league.
  **NETWORK GAME** blinks NETWORK NOT FOUND, as the original does without a network.
  Use MULTIPLAYER on the game selector to race other drivers.

Setup generates **12 layouts**. A new profile offers the first three forward circuits.
The first three league awards open one more forward circuit each, and the final award
opens all six reverse layouts and adds the prize car to the selection screen.
Each direction keeps separate records, replays and TIME ATTACK ghosts. The intro cycles
through the forward circuits.

The final league award also opens AFTERBURNER in **OPTIONS > DIFFICULTY**.
Win a **NORMAL GAME** race against rivals on that earned setting and answer
**PLAY AGAIN?** to unlock **TSE OVERDRIVE**. This optional remaster setting
raises rival speed targets in normal races. The game remembers your choice.
Shortcut access, developer unlocks, stopped clocks and automated runs do not
count toward the unlock.

In **CAR SELECTION**, choose the second entry of a standard car for the manual
gearbox and its alternate paint. It starts in neutral. Hold Accelerate and **Left Alt**
or **RB** through green to engage first. Release and press again for each upshift. Use **Left Ctrl**
or **LB** to shift down. Going below first selects neutral. You can change these inputs under
**SETTINGS > CONTROLS**. Older installations keep their existing roster until you regenerate content.

Screamer 1's profile (the name, the options, the records, the
kept replays and the TIME ATTACK ghosts) is the remaster's own; the original's save file is never
read.

Content generated before the original front end existed has no front-end pack: SCREAMER then opens
the remaster's own Screamer 1 page (QUICK RACE, TIME TRIAL) instead. Generate the content again to
get the original flow.

The engine's additions with no counterpart in the original (time of day, weather and the day cycle,
the quality presets and DLSS, the free cameras, the reset key, car and environment damage, the
slight 3D look of the HUD, the generated mirror tracks) stay in SETTINGS or are optional extras;
they are not added to the original menus.

### The classic driving model

Screamer 1 races are driven with the **classic S1 driving model**: the remaster's own
implementation of the original's driving behaviour, with its per-car and per-track values read from
the content's driving data. The local generation writes that data (`MAP1_drive.json`) from your own
original files, the installer validates it, and the installed `tse.exe` and its menus pass it to
the race. Content generated before the driving data existed keeps the arcade model, and the log says
so. The rule and the development override `--driving arcade` are described in
[installation](docs/INSTALLATION.md#driving-model-of-s1-races).

### Content generated from your own copy

Nothing of the game is in this repository or in a release. The local generation reads the original
archives of your copy and writes, on your machine, the tracks and the cars, their HD textures
(Real-ESRGAN by default; the CPU path only when chosen explicitly), the cockpit, the classic driving
data, the original front end's pictures, fonts, menu objects, texts and sounds, the trackside camera
posts and the race HUD's art. The installer checks the result against your originals before the
game uses it. Each reverse layout uses its own original racing lines and track markers.
Both directions share the same HD textures. See
[local generation](docs/LOCAL_GENERATION.md) and the
[distribution policy](docs/DISTRIBUTION_POLICY.md).

Setup looks for your copy's CD image. The engine [plays songs directly from it](#music).
Without a CD image, Screamer plays the FM songs from your local game files.

## Requirements

- **Minimum:** Windows 10 or 11 (64-bit) and a DirectX 12 graphics card with 4 GB of video memory.
  Allow several GB of free disk space for generation and installation. Setup temporarily
  holds both copies of the content. Retained versions take additional space.
- **Recommended:** an NVIDIA RTX card for ray tracing and [optional DLSS](#optional-dlss-on-windows).
- **Your own copy of Screamer (1995).** GOG is the verified edition. Setup can also try
  other editions if their archives are readable.

## Installing and starting

1. Extract the entire Windows ZIP and open **`bin\tse.exe`**.
2. Select **Install and play**. If setup needs your copy, select **Choose and install**
   and pick the folder containing `DATA` and `GFX`, or its GOG parent folder.

Setup checks your files, prepares the tools, builds the tracks and starts the game.
Allow several minutes. Press Esc to cancel before activation. If a previous installation
is present, **Update and play** asks for confirmation first.

Next time, look for **The Screamer Experience** in the Windows Start menu or open
`%LOCALAPPDATA%\The Screamer Experience\installation\tse.exe`.

### Other setup options
Setup recommends HD textures on NVIDIA (up to 108 MB) and CPU textures on other
adapters (up to 68 MB). It remembers a previous CPU choice. **More options** lets
you change the recommendation, check a different folder or use **Manual setup**.

If the files differ from the GOG reference, choose **Try unverified copy** and confirm
**Try this copy anyway** to attempt generation. Incomplete or damaged copies can fail.
See [edition checks and compatibility reports](docs/LOCAL_GENERATION.md#known-editions).
Setup never downloads game data.

**CD music is optional.** When setup shows **Found**, installation links your disc automatically.
You can also open **More options**, select **Choose music CD** and open the `.cue`
file beside its `.bin` file. If you move the files later, reopen the downloaded
`bin\tse.exe` and select **More options**, then
**Set installed music CD**. This updates the link immediately without regenerating content.

With content available, the game selector opens. An installation keeps validated versions side by side. The installed
`tse.exe` checks the active version and its content before starting it, an update is staged and
then activated explicitly, the previous version stays available for a rollback, and the profile is
kept outside the versions ([installation and updates](docs/INSTALLATION.md)).

**Manual setup** lets you choose each step. For an existing installation or a different
saved source, review the confirmation before proceeding. Setup prepares a private
[Python runtime](docs/INSTALLATION.md#private-python-runtime) and the optional
[Real-ESRGAN tools](docs/INSTALLATION.md#real-esrgan-and-cpu-bicubic).
Choose **Generate and install**, then **Start game** when validation finishes.

Keep `bin\tse-setup.exe` beside `bin\tse.exe`. The game closes to free the GPU while the
progress window runs. If setup detects competing work or cannot monitor the GPU,
choose **Retry** or **Use CPU bicubic** in that window. Setup never changes quality
by itself. See [generation and recovery](docs/INSTALLATION.md#generate-and-install).

**Where your saves are.** An installed `tse.exe` keeps the settings, the records, the ghosts and
Screamer 1's profile (with its kept replays and TIME ATTACK ghosts) in the installation's
`profiles/default/` folder, which updates never replace. A standalone build uses
`%APPDATA%\TheScreamerExperience\` by default. If only the old `OpenScreamerRTX`
folder exists, the engine renames it once, including all files and subfolders.
If both exist, the engine uses the new folder and leaves the old one untouched.
See [profile locations and migration](docs/INSTALLATION.md#profile-locations-and-migration).

Missing saves start fresh. Before replacing a damaged or empty save, the game keeps
the original beside it with a `.bak` suffix and logs the backup location. If that
name is taken, it uses `.bak.1`, `.bak.2` and so on. The game leaves files from
newer versions untouched. Use a compatible version to update those files.

After you generate content again, compatible replays and TIME ATTACK ghosts
remain usable. If a track or car changed, select the record to see why its
replay is unavailable. TIME ATTACK warns you at car selection, starts solo
and backs up the old ghost before saving a replacement. See
[recording checks and recovery](docs/INSTALLATION.md#recordings-after-regeneration).

### Optional DLSS on Windows

The Windows ZIP runs at native resolution without NVIDIA runtime DLLs. On a compatible RTX card,
you can install DLSS and DLAA separately. The engine never downloads these files. Close the engine
and review `bin\nvngx_dlss.license.txt` and the notices in `licenses\nvidia-streamline` first.

Open PowerShell in the extracted folder and run `.\Install-DLSS.ps1`. This downloads the
[Streamline 2.14.16 SDK from NVIDIA](https://github.com/NVIDIA-RTX/Streamline/releases/download/v2.14.16/streamline-sdk-v2.14.16.zip)
(276 MB), verifies its SHA-256, installs only the four runtime DLLs below and removes the temporary
download. For an offline install, use `.\Install-DLSS.ps1 -Archive .\streamline-sdk-v2.14.16.zip`
with a copy of that archive.

If PowerShell blocks scripts, download the same ZIP and run
`Get-FileHash .\streamline-sdk-v2.14.16.zip -Algorithm SHA256`. Continue only if the hash matches
`32041e51db0cab709a271b72a352281b690c2abbd669a827809401a5dd23956b`.
From the SDK's `bin\x64` folder copy only `nvngx_dlss.dll`, `sl.common.dll`, `sl.dlss.dll`
and `sl.interposer.dll` into the release's `bin` folder beside `tse.exe`. Never mix versions.

The engine looks for the DLLs beside its own executable. When running directly
from the extracted release, choose an upscaling mode in graphics settings.
[S1 setup](docs/INSTALLATION.md#transactions-and-recovery) installs a separate
engine without these DLLs. Updates and rollback leave the optional files in
the extracted folder untouched.

To remove optional DLSS from that release, close the engine and remove only
those four DLLs from the extracted release's `bin` folder.

## Contributing

Developers are welcome. Read the [contributor guidelines](CONTRIBUTING.md) first: they explain the
project's principles, how to set up, how work is organised, the clean-room rule, and what a pull
request needs. Questions and ideas go to GitHub Discussions. Everyone follows the
[code of conduct](CODE_OF_CONDUCT.md).

## Licence and trademarks

The project's code is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE): use,
change and share it freely for any non-commercial purpose. Third-party components keep their own
licences ([notices](THIRD_PARTY_NOTICES.md)).

The Screamer Experience is an unofficial fan project, not affiliated with or endorsed by the rights
holders of Screamer, Milestone or Virgin Interactive. "Screamer" and the original logos belong to
their respective owners. NVIDIA, RTX and DLSS are trademarks of NVIDIA Corporation.

Relation to OpenScreamer: [OpenScreamer](https://github.com/ItsDanik/openscreamer) by Danik is a
separate reimplementation of Screamer and Screamer 2 in C (GPL-3.0). This project's file-format and
behaviour work was done independently and cross-checked against OpenScreamer's documentation, which
is credited; no OpenScreamer code is used.

## Developer notes

The sections below are for people working on the engine and the tools. They describe what the code
does today; the [design history](#design-history) explains how it got there. Most engine features
can be tried from the command line on a track exported for development (`--track work\MAP1.scrm`);
the menus start their races with the same options.

### Build and test

Requirements: Visual Studio 2022 with "Desktop development with C++" and a current Windows SDK (it
provides `dxc`), PowerShell, and Python 3.12 for the tools and the tests (see the
[contributor guidelines](CONTRIBUTING.md)).

```
build.bat            release build -> build\release\bin\tse.exe
build.bat debug      debug build
build.bat devsl      use Streamline development DLLs (on-screen debug info)
```

The first build fetches the Streamline SDK and the ymfm chip library into
`third_party/`. The build verifies the pinned ymfm archive and selected sources
on each run. See the [third-party notices](THIRD_PARTY_NOTICES.md).

Run `build\release\bin\tse.exe --opl-test tone.wav` to write a one-second
stereo WAV with a synthetic OPL2 tone. This checks FM synthesis without
game files or an audio device.

The tests run without any game file; tests that need generated content skip themselves:

```
tools\test_classic_driving.bat            native tests; also test_frontend_pack, test_s1_intro,
                                          test_s1_attract, test_s1_menu, test_s1_sound, test_opl_player,
                                          test_s1_replay, test_s1_attack, test_s1_scenery_native,
                                          test_tyre_support, test_engine_units
set TSE_INSTALL_TEST_EXE=%CD%\build\release\bin\tse.exe
python tools\run_ci_tests.py              the Python suite (numpy, pillow, scipy)
powershell -File tools\menu_tests.ps1     the front end's scripted tests (tests\menu\*.txt;
                                          -Index FILE: with your own content index)
```

Python tools (extraction / export), one-time setup:

```
C:\Python312\python.exe -m venv tools\.venv
tools\.venv\Scripts\python.exe -m pip install numpy pillow scipy
```

The local generation pins its own tool and dependency versions (`tools/recipes/`,
[local generation](docs/LOCAL_GENERATION.md)).

### Game data for development

You need a legitimate copy of Screamer (1995), for example the DRM-free GOG release. The developer
tools look for it under `game/` (`game/Screamer/SCREAMER/...`). Everything the tools generate under
`work/` is derived from those files: keep it local and never redistribute it. Neither folder is part
of the project.

### Developer helpers

These are development tools, not the product path (users start `tse.exe`):

```
tse.bat [--check]     the hash-checked local S1 MAP1/Shadow bundle of the early builds
                      (build\s1_demo, work\s1-demo); --check verifies it without starting;
                      demo_s1.bat is its older name
demo.bat              track 1, raced directly without the menus (the first run extracts the
                      archives from game\ and exports the track into work\)
demo.bat MAP5         any of MAP1..MAP6
demo.bat MAP1_reverse generated tracks, made on first use (demo.bat list shows all of them)
```

The original reverse layouts use `MAP1I.scrm` through `MAP6I.scrm`. To try one with a
local index and its own driving data, follow the [developer workflow](docs/DEVELOPING_WITH_YOUR_COPY.md).

The separate development tool `tools/track_variants.py` builds extra layouts such as
`MAPn_reverse`, `MAPn_mirror` and `MAPn_mirror_reverse`. `tools/track_builder.py`
uses `tools/track_layouts/*.json` to assemble new circuits from the original road
pieces (`MAP1_hills`, `MAP5_serpent`, `MAP6_spirals`) and alternative routes
(`MAP1_alt`, `MAP4_alt`, `MAP5_alt`, `MAP6_alt`). Options after the track name
go to the engine.

### Front end

Every menu choice is an engine option: the menus start a race with a command line (the log prints
it). A command line that names a race (track, course, pack, test scene, frames, screenshots,
headless modes) skips the menus; `--menu` forces them, `--test-scene` gives the old start without
options. The front end reads a content index: an installed `tse.exe` passes its version's own; for
development, `tools/content_index.py` writes one from your exports (`work\content_index.json`), and
a listed export that has been moved or removed is skipped on the next launch.

```
python tools\content_index.py                          the tracks, cars and routes the menus offer
                                                       (work\content_index.json; --help: folders)
python tools\content_index.py --check work\content_index.json   validate track and route leg exports
tse.exe                               the menus (arrows / Enter / Esc, pad, mouse)
tse.exe --menu --menu-script tests\menu_video.txt --frames 900 --record menu.mp4
tse.exe --menu-test tests\menu\s1_menu.txt --content-index FILE   one scripted menu test, headless
tse.exe --menu-preview DIR --width 1920 --height 1080   CPU previews of every screen
tse.exe --s1-intro-preview DIR --height 1080           CPU previews of the S1 intro and main page, 4:3 to 21:9
tools\test_s1_intro.bat                                headless test of the S1 intro's timeline
```

For development, point `--work` at the directory containing the generated `.scrm` files
and write the index outside it. Players still use the installer.

```
python tools/content_index.py --work work/generated/content --out work/dev-index.json
python tools/content_index.py --check work/dev-index.json
build\release\bin\tse.exe --content-index work/dev-index.json
```

The tool lists the S1 front-end pack (`frontend/S1_frontend.json`) when present. It looks
beside each track for matching `_drive.json` and `_cameras.json` files and the HUD table
(`GAME_hud.bin` with its atlas). Standalone exports can omit these files. A track mismatch
stops the write and leaves the previous index intact. Without the pack, SCREAMER opens the
remaster's own page: QUICK RACE (track, car, laps, opponents, time of day, weather) and TIME TRIAL
(laps, lap records and the ghost of the best lap). These races, unlike Screamer 1's, have a pause
menu on Esc (pad Start: resume, restart, camera, settings, quit to menu, quit game) and a results
screen after the finish. `tse.exe --track work\MAP1.scrm --time-trial --laps 5` starts a time trial
from the command line.

Settings: `settings.json` in the profile folder (see [where your saves are](#installing-and-starting);
lap records `records.json` and ghost laps `ghosts\` next to it, Screamer 1's `s1_profile.json` too;
`--settings FILE`, `--records FILE`, `--ghost-dir DIR`). Plans: the S1-072 increments (below) and
`docs/plans/20261129_205634_frontend.md` (the remaster's own menus).

### Original HUD

The in-race HUD is the game's own race screen (STARTH.EXE, hi-res set): the LAP / POSITION /
TOTAL / LAP TIME / BEST LAP labels, the outside-view rev counter with its km/h and gear
windows and needle, the GAMEH.FNT digits in the race screen's colours, the countdown, the
start lights and the radar with the track's walls, opponents and player arrow. Positions,
fonts, colours, the needle and its easing, the radar scale and the sprite placement follow the
original's race screen; the art is only upscaled (x4), and the 640x400 screen keeps its 4:3
proportions at the display height with the left and right groups anchored to the screen edges on
wider displays.

- `H` hides / shows the HUD, `--no-hud` starts without it.
- `--hud-flat` draws the original look only upscaled. By default the HUD has a slight 3D
  effect: the corner groups are turned 12 degrees towards the centre, with a soft drop
  shadow and a bevel lit from the top left.

In Screamer 1's races the HUD and its clocks follow the original: the start lights go from off to
one red and two red at 2-second steps and turn green at 6 seconds, when the race starts; the
checkpoint countdown is the classic model's own clock, with the bonus time of the chosen
difficulty; TOTAL and LAP TIME run from the first crossing of the line; BEST LAP starts at the
track's lap record. POSITION shows 10 on the grid. The radar turns with the car's direction
of motion. Press M to cycle through 1×, 2×, 3× and off. Elsewhere the first HUD's
approximations remain: without the classic model the countdown adds time at three splits per lap,
and in a race without a player car the start lights show green for the first two seconds (with
`--player` they follow the race's countdown: red, red, green at GO). In a coast-to-coast course
(frozen) the HUD shows TOTAL and POSITION only (the route map draws the clock).

The art is generated from your game files by the local generation (never distributed): the pinned
recipes (Real-ESRGAN by default, CPU by explicit choice; see
[LOCAL_GENERATION](docs/LOCAL_GENERATION.md)) run `tools/hud_assets.py` as a stage that writes
`GAME_hud.png`, `GAME_hud.bin` and `GAME_hud.json` next to the track, where the engine looks for them: the
labels (IMPLET_H.PKC), the rev counter (IMPRES_H.PKC) and the radar's sprites (GAMEH.SPR 4-5) through the
recipe's network, the HUD's glyphs (GAMEH.FNT) by scale4x like every font, and the track's radar walls
(MAPnH\MAPn.MMP). The start lights and the big font are the front-end pack's. For development without
the network:

```
tools\.venv\Scripts\python.exe tools\hud_assets.py --game DIR --palette COL --out STEM --nearest
```

writes a pixel-replicated atlas (with the start lights) from an extraction folder. Without the atlas
the engine draws a plain HUD. `tools\scrspr.py export`
writes previews of every sprite, font and picture to `work\agent_hud` for inspection.

### Races, cars and keys

In a race started from the command line the cars start from the grid, one per racing line of the
track (up to ten; `--opponents N` sets the number of AI cars), and the AI cars follow the original
opponent racing lines (the remaster's kinematic model: steering, body roll and pitch, drift,
wheelspin, tyre smoke); the camera and the HUD follow car 1. Screamer 1's NORMAL GAME puts nine
opponents ahead of the player, as the original.

In local Screamer 1 races, press **C** to cycle from near chase to cockpit,
bumper, far chase, trackside, orbit and back to near chase. Wait for each
camera move to finish before pressing C again.
Races launched from the menus save the view and radar zoom in the Screamer 1 profile.
Hold OEM 3 (the grave accent key on a US keyboard) with F1 through F4 or M to use
the renderer shortcuts or mute music in these races.

In a single-player Screamer 1 race started from the menus, press **Esc** or
**Start on the gamepad** as soon as the starting grid appears. Choose
**Seat and mirrors** from any driving view. Move up or down to choose a
setting and left or right to adjust it. Mirror adjustments keep the road
and dashboard in place. If the glass lies outside the view, a small inset
shows the reflection from your seat. **Apply** saves this car's view. **Cancel** or Esc discards the
preview. To reset this car, select **Restore defaults**, then **Apply**.
Choose **Resume** to drive again or **Restart or exit** for the original retry prompt.

The general controls are C for camera, H for HUD, P for pause, F1 to cycle DLSS modes,
F2 vsync, F3 debug views, F6 original nearest texels vs bilinear, F7 ray-traced shadows,
F8 original / HD textures, F9 ray-traced reflections (car paint, glass, reflective HD texels),
G glass look, V wind strength, B grass, K motion blur, J bloom, U post effects, M music mute,
N next song, + / - music volume, Backspace repair all cars. Esc quits a race started from the
command line. In a live race started from the menus it opens the pause menu.

The cars collide with each other and with the track: footprints from the car models, walls
and objects from the track mesh near the racing lines (not what the original drivers go
through: seam skirts, light shafts), impulse response mapped back onto the racing-line model (a player's car takes the response on
its own driving model). Each tyre stands on the road under its own tread and the body rides on
four spring-dampers (kerbs, crests and banking show in the suspension; the collision pass is
unchanged). The contacts dent and break the cars in real time (`--no-damage` for
the original meshes, Backspace repairs them). A car that stays close behind the Bullet's jet gets
its paint browned and charred where the exhaust hits it and its windscreen lightly smoked
(`--no-scorch` turns that off).

The cars damage the track too: scrapes leave the car's paint, tyre rubber and gouges on walls
and barriers, impacts leave crumples or cracks; hard hits bend guard rails, chip concrete
(pieces fly off) and make fences, posts and signs lean or break (a deformable copy of the wall
around the hit, ray traced like a damaged car; collisions stay as they were). Grass stays
flattened along the tyre paths, under debris and under a car that stopped on it, with mud
tracks. `--no-env-damage` turns it off, Shift+Backspace restores the track, a restart does too.

### The player's car and the driving models

`--player` puts you in car 1 (the AI drives the others) after a 3 s countdown. The defaults are arrows / WASD,
Space for the handbrake and R to reset, or an XInput pad (RT / LT, left stick, B handbrake, Y
reset). On an original S1 track whose content has the classic driving data (`--driving-data
FILE`, which the installed `tse.exe` and its menus add) the car drives with the classic S1
model; otherwise, and with `--driving arcade`, the driving model is arcade
(speed-dependent steering, grip-limited yaw, drift at the limit, slopes, short jumps); the road
edges are soft walls, and the collision pass adds the real walls, objects and the other cars.
The log names the model and the reason.

```
tse.exe --track work\MAP1.scrm --player
tse.exe --track work\MAP1.scrm --autopilot --sim-only 150   (3 laps, no window or GPU)
```

Test options: `--autopilot`, `--input-script FILE` (see `tests\wall_reset.txt`), `--sim-only S`,
`--trace FILE`; `--help` lists them.

### Music

The engine reads CD audio from your external image for the attract race, menus and races.
Setup saves only the location of the CUE file. Keep the matching BIN alongside it.
You can also set the location from the installation directory with
`tse.exe --install-music-cue "path\to\disc.cue"`.
`--music-cue FILE` overrides the location for one run. A development checkout still looks
for `game\Screamer\cd\Screamer.cue` by default. See [installation](docs/INSTALLATION.md#cd-music).
`--music original|off` chooses the source and `--music-volume V` the level. With
`original` and no CD selected or found, Screamer plays your local HMP songs through
an emulated OPL3 using the instrument banks in the generated front-end pack.
It reads the title, menu and race order from the pack and repeats the current song.
Profiles saved with the former folder source switch to `off` until you select Original.

To check a local FM song without a CD image, run
`tse.exe --fm-test out.wav --s1-front S1_frontend.json --music-slot title`
with the path to your generated manifest. The test checks two loops and saves one.
Other slots are `menu` and `map1` through `map6`. Keep the audio private.
See the [soundtrack](docs/plans/20261129_061157_soundtrack.md) and
[FM playback](docs/plans/20261221_214821_fm_fallback.md) plans.

### Shadow body geometry

Screamer 1's Shadow (`AUTO00`) is reconstructed by `tools/repair_shadow.py` at export: real
geometric wheel openings, bounded wheelhouses, metal/glazing thickness, polygonal window trim,
and 64-segment tyres and profiled rims. Rim artwork is centred on the rotation axis, and the
steering pivots move to the tread centres without moving the wheels in their neutral pose.
The original exterior artwork and proportions are retained; the underbody and liners are
matte rather than clear-coated paint.

The tool upgrades local v4/v5 exports, including its earlier revision; use `--out FILE.scrm`
for a separate candidate and keep backups before upgrading existing assets. It identifies the
Shadow by its own model in the user's extraction (`--extract DIR --track MAP1`): the car's wheels
must sit at the wheel pivots of `MAP1H/AUTO00.3DX`, so Rally's `AUTO00` is never taken for this
car. Current-revision exports are left unchanged. Non-car meshes and all post-mesh data remain
unchanged.

Regression checks use the project's numpy-enabled Python:

```
python -I tools/test_repair_shadow.py
python -I tools/check_shadow_views.py work/MAP1.scrm --extract work/extract --track MAP1 --out work/shadow_views.json
tse.exe --track work/MAP1.scrm --hole-check cars --hole-check-car 0 --hole-check-body --paused --mode off --width 1920 --height 1080
tools\test_tyre_support.bat
python -I tools/check_shadow_contacts.py --exe build/shadow-check/bin/tse.exe --track work/MAP1.scrm --out work/shadow_contacts
```

The CPU check includes full steering, bump/droop travel and spinning rims. It records
background pixels between separate moving components as `assembly_clearances`, separately
from holes in the body or a wheel. The focused GPU check samples 792 views, above and below
the selected car, at two distances. It measures actual depth coverage rather than reflected
background colour. `--hole-check-body` isolates the body/glass and fails on holes or empty
coverage; `--hole-check-look` is for normal-colour visual inspection, not quantitative counts.
The existing unfiltered `--hole-check cars` keeps its original camera sequence. Screenshots
and moving-wheel video remain necessary: sampled coverage alone does not certify appearance
or every possible collision.

The rebuilt car's acceleration lean is applied through its sprung body and bump stops, not
as a second visual rotation through its wheels. Tyre support accounts for road triangles
between the old sample points; contact boxes include steering-dependent tyre extents. The
contact regression checks racing, rear impacts, wall strikes, T-bones and sideswipes, including
car-selection swaps.

### Time of day and weather

Local Screamer 1 races start at the circuit’s usual hour and run a full
day in **72 minutes** of race time by default, in either direction.
In **Settings → Weather and Time → Day Cycle**, choose **36 min** or
**12 min** for a faster day. **Off** keeps the sky at the starting hour.
Use **Time of Day → Track Default** for the original lighting, or choose
another starting hour. Existing profiles get the new 72-minute default
on their first run with this option.

Standalone command-line races keep their original defaults. Some tracks have their
own sky (`--track-sky off` gives every track the plain default): MAP2 dynamic weather, MAP4 a
night with the moon near full and the stars, MAP5 a sunset, MAP6 a sunrise (both run 75 minutes
of sky in a 4-minute race).

```
tse.exe --track work\MAP1.scrm --time-of-day 23                  night, car headlights
tse.exe --track work\MAP1.scrm --time-of-day 17 --day-cycle 72   sunset into the night (72 min per 24 h)
tse.exe --track work\MAP1.scrm --sky-run dusk-to-night --run-minutes 5   a run that covers dusk
tse.exe --track work\MAP1.scrm --weather cloudy|overcast|rain|fog|dynamic [--wind calm|breezy|storm]
tse.exe --track work\MAP1.scrm --weather clear --weather-change 60:rain   rain from 60 s
tse.exe --track work\MAP1.scrm --time-of-day 23 --moon-phase 0.5  full moon
tse.exe --track work\MAP1.scrm --look headIntensity=3,fogDensity=0.02   tune any look value
tse.exe --look-list                                              look values and defaults
tse.exe --track work\MAP1.scrm --env-dump out.csv                CPU only: sky, weather, moon, horizon
tse.exe --track work\MAP1.scrm --time-of-day 23 --sim-only 60    CPU only: lamps, light list, driving
C:\Python312\python.exe tools\plot_environment.py out.csv                    plots of a dump
```

Keys: F10 next time of day (sunrise, noon, sunset, dusk, night of the track's sky; the clock runs
on from there), F11 next weather (clear, cloudy, overcast, rain, fog, dynamic).

- Sky: the sun follows its daily arc for the track's latitude and heading (the original sun at
  noon), rises and sets with a visible disc, a warm horizon and the purple belt after sunset; an
  analytic twilight sky tints the painted panorama, so its clouds stay. Stars (many faint, few
  bright, a faint Milky Way, twinkling near the horizon) turn with the night; the moon shows its
  phase, which changes day by day, and lights the night with ray-traced shadows.
- Dusk and night blend the unlit original into a lit model: sky light plus sun or moon with
  ray-traced shadows plus the car lamps; the fog follows the sky.
- At night, each working headlight illuminates a broad area near the car and a narrower
  area farther down the road. Shadows use ray tracing when available and a depth map
  otherwise. Nearby cars share a budget of 16 local lights. The lamps glow in fog and rain.
  Tail lights dim at night and brighten when braking.
- Weather, at any time of day: only rain wets the road, which dries slowly afterwards; with ray
  tracing, covered ground (tunnels, bridges) stays dry. Wet ground is darker, in puddle patches,
  and mirrors the lamps as streaks. Fog and clouds never wet it. Dynamic weather changes from
  one state to the next every few minutes (fog likelier at dawn). Rain streaks are drawn over
  the image, wind slants the rain; the cars throw water spray (car effects, below).
- Rain changes the driving: on a wet road the cars have less grip (x0.75), corner and brake
  earlier and slower, slide more, keep longer gaps; the player's car has the same grip; bodywork
  slides more easily along walls. `--wetness W` makes the road at least that wet without rain
  (film, spray and driving alike).
- Tracks painted at night (MAP4) keep their look and have their lamps on at any hour; on the
  coast-to-coast course (frozen) the MAP4 leg is a local night, and at night the fork and finish
  gantry boards are lit (`--course ... --sky-run night` or `--time-of-day 22.5`).

### Car effects

Tyre smoke (a lit, billowing flipbook), dust off the road, skid marks as wide as the tyres,
sparks and glows where cars touch each other or the walls, and the Bullet's jet flame (heat
haze, light on the road). On a wet road the tyres throw water instead: droplets, spray and a
mist behind each car, splashes when braking hard or over kerbs, darker tracks in the water film;
no rubber marks. The smoke and spray take the weather's light and wind. Keys: F12 effects
on / off, Shift+F12 quality; `--no-effects`, `--effects-quality low|medium|high`, `--effects-test`
(synthetic scrapes and impacts), `--effects-dump DIR` (flipbook previews). `--sim-only` runs
their CPU side too and prints what reached them ("Effects run:"). Plan:
`docs/plans/20261129_003618_effects.md`.

### Road and terrain relief

The modern renderer derives fine shading normals from the ground texture. Asphalt, dirt, gravel,
grass, concrete and snow use material-dependent profiles that fade as details become distant.
Fresh Rally exports tag cobbled road sections for a stronger profile and deeper-looking joints.
Use `--look groundRelief=0,pavingRelief=0` to compare the same view with relief disabled.

### Waterfalls

The original animates its waterfalls with texture frames. Each animated texture
cycles through its frames 1.2 times a second.
The optional development exporter (`tools/waterfalls.py`) finds the animated water
materials, keeps their rock texels and marks the water in the atlas alpha, turns
the faces into falling sheets and adds a plunge pool where the
water lands. The sheet shader (`shaders/Water.hlsli`) runs the water down at free-fall speed
(streaks stretch as it accelerates), with tongues, streaks, foam flecks, aerated white water,
glassy thin water at the lip and the edges, Fresnel sky reflections and light through it against
a low sun; the pool has foam boiling where the water lands, rings running out, streaks drifting
away and ripples (ray-traced reflections; rain rings in the rain). The effects add mist rolling
out of the pool, spray and droplets, spray off the lower falls, and a faint rainbow in the mist
with the sun behind the camera. The water casts no hard shadow (its rock does); reflections see
it. Day, night and rain take the scene's lighting; the motion vectors stay the geometry's.
Both current generation recipes use `--no-waterfalls` during export. They retain the
original animated faces and their HD texture frames.

```
--no-waterfalls          the original's first frame, no pool or mist (re-exporting with
                         --no-waterfalls after the track name keeps the original faces)
--waterfall-flow S       flow speed (default 1)      --waterfall-foam S    white water (default 1)
--waterfall-ripple S     ripples and streak relief    --waterfall-mist S    mist, spray (0 = none)
--no-rainbow
python tools\waterfall_preview.py work\MAP2.scrm work\preview --light all --gif   CPU previews
```

Animated textures: every scenery texture with frames runs them as the original does (the same
clock: frame = frames x phase >> 14, 1.2 loops a second): flags, START and CHECK POINT banners,
the video screens, the neon signs of MAP4, the dot-matrix board and the sea of MAP5
(`tools/flipbook.py`: a frame table per material at the end of the atlas; HD packs built by
`hd_textures.py` carry every frame). `--original-anim` shows every animated texture as the
original's flipbook, the waterfalls too (their 22 frames instead of the flowing water, no pool,
no mist); `--no-anim` freezes them on frame 0; `export_track.py ... --no-anim` exports without
the tables. `python tools\flipbook_preview.py work\MAP5.scrm work\preview` draws a few frames of
each on the CPU.

Moving models follow the linked paths and speeds in the local game files. Animated
assemblies use their stored poses. The scenery clock advances on the grid and follows
the replay position. Use DETAIL LOW to hide moving models, or MID and HI to compare
their viewing distances. See [moving models](docs/LOCAL_GENERATION.md#moving-models).

Plan: `docs/plans/20261129_194617_waterfalls.md`.

### Post-processing

After DLSS / DLAA (which always gets the sharp scene), at display resolution, before the effects
overlay and the HUD (smoke, spray, sparks, lamp glows, rain streaks, HUD and route map stay sharp):

- Light motion blur: a reconstruction filter (tile max velocity, neighbour max, a depth-aware gather
  of up to 10 jittered taps) on the scene's motion vectors and depth. The shutter is 0.25 of a 60 Hz
  frame by default (the same look at any frame rate) and the blur is clamped to 1.2 % of the screen
  height on each side. The camera's own car in the chase, interior and orbit views keeps only 15 % of
  its blur, so it stays crisp while the road and the scenery blur; other cars, their wheels, and the
  trackside view blur with their motion.
- Bloom: energy-conserving dual-filter pyramid (6 levels) from the HDR colour: the sun and highlights
  by day, lamps, tail lights, lit signs and headlight pools at night (threshold 0.5 and a gain of 2.5
  on the lamps' bright part at night, by darkness or on a night track).
- Vignette (slight by default); chromatic aberration at the screen edges at speed and film grain
  (off by default); a wider chase-camera field of view at speed (off by default).

```
--motion-blur S   0..1 (default 0.5; 0 = off)    --motion-blur-samples N (4..16, default 10)
--motion-blur-radius P  longest blur, % of the screen height (default 1.2)
--motion-blur-car S  blur the camera's car keeps (default 0.15)
--bloom S         0..1 (default 0.5)             --vignette S (default 0.25)
--bloom-night-threshold T (default 0.5)          --bloom-night-gain G (default 2.5)
--chromatic S     0..1 (default 0)               --grain S (default 0)
--speed-fov DEG   chase FOV + DEG at 300 km/h (default 0)
--no-postfx       the plain image as before      --postfx-debug mask|tiles
```

Keys: K motion blur, J bloom, U all post effects (A/B). `tools/postfx_preview.py` runs the same
math on the CPU (screenshots, synthetic fields). Plan: `docs/plans/20261129_173946_postfx.md`.

### Command line

```
tse.exe --track work\MAP1.scrm [--mode off|dlaa|quality|balanced|performance|ultraperf]
                 [--no-vsync] [--camera chase|static|orbit] [--follow N] [--no-hud] [--no-rt]
                 [--no-reflections] [--no-glass] [--wetness W]
                 [--view color|motion|depth] [--paused] [--time T] [--fullscreen] [--orbit R H]
tse.exe --track work\MAP1.scrm --frames 600 --record clip.mp4    (10 s video, needs ffmpeg)
tse.exe --track work\MAP1.scrm --damage-test                    (scripted crashes; --no-damage, Backspace repairs)
tse.exe --track work\MAP1.scrm --sim-only 9 --damage-test --damage-dump DIR   (headless: PLY dumps)
tse.exe --track work\MAP1.scrm --scorch-test --camera orbit   (car 0 held behind the Bullet's jet:
                                     paint charred, windscreen smoked; --sim-only 10 --damage-dump DIR, then
                                     tools\scorch_preview.py DIR: CPU previews)
tse.exe --track work\MAP2.scrm --env-damage-test --env-view rail|scrape|grass|concrete|fence
                                     (scripted wall hits, a scrape and a car across grass; camera at the site)
tse.exe --track work\MAP2.scrm --sim-only 12 --env-damage-test --env-damage-dump DIR
                                     (headless checks; tools\env_damage_preview.py DIR draws the patches)
tse.exe --frames 120 --screenshot out.png                          (procedural test scene)
tse.exe --track work\MAP1.scrm --crash-test --frames 330 --follow 3 --record crash.mp4
                                     (scripted rear-end, wall, T-bone and side-swipe collisions)
tse.exe --track work\MAP1.scrm --sim-only 135 --verbose   (3 laps without window or GPU:
                                     lap times, every contact, contacts per lap, physics cost)
tse.exe --track work\MAP1.scrm --sim-only 135 --physics-trace map1.trc [--physics-legacy]
                                     (per-frame poses and tyre / body contact measurements for
                                     tools\physics; --physics-legacy = the first collision round)
tse.exe --help
```

DLSS and DLAA need a compatible NVIDIA RTX GPU and the optional Streamline runtime.
If either is unavailable or the requested mode fails, the renderer uses native resolution
without temporal anti-aliasing. Without DXR 1.1, the renderer uses raster lighting
and sky reflections on glass. The remaster's title screen, **Settings > Graphics** and
the window title explain the fallback. Your saved preferences remain in place.

On GPUs with unified memory, the engine starts with raster lighting even when the
driver reports DXR 1.1 support. Ray tracing caused long waits on the integrated GPU
we tested. To try it on a capable shared-memory adapter, use `--allow-uma-dxr`.
This switch leaves the saved settings unchanged. `--force-raster` takes precedence.

Use `--force-raster` to skip ray-tracing pipelines and acceleration structures for the
whole session, including races launched from the menu. The separate `--no-rt` and
`--no-reflections` switches start with ray-traced shadows and reflections off,
respectively. To check both fallbacks together on a compatible GPU, run
`tse.exe --menu --force-raster --no-streamline`.

### Ray-traced reflections and glass

Ray-traced reflections (DXR 1.1 inline ray queries, one ray per reflective pixel; nothing
changes without DXR): clear-coated car paint, glass (material type 160, the car windows,
exported as pattern bit 15) and opaque HD texels with alpha below 255 on walls and facades
(reflectivity = 1 - alpha / 255, written by the HD texture pipeline). The road and other
ground faces never reflect in dry weather; in rain (the weather's wetness, or `--wetness W`)
they get a water film where the sky sees them: asphalt, concrete, markings and kerbs, not
grass, soil or plants. `tools/reflection_testpack.py` builds test HD packs (glazed facade
windows, or every material reflective). Plan and measurements:
`docs/plans/20261129_003010_rt_reflections.md`.

Glass look (G, `--no-glass`, on by default; works with or without ray tracing, reflecting only
the sky without it): car windows are dark tinted glass over the cabin (seats, trim, and the
world through the far windows) instead of their painted sky texture, building panes are glass
over parallax rooms (interior mapping, each room lit differently), both with physically based
Fresnel (Schlick). Building panes come from the HD pack: `tools/glass_textures.py` finds the
painted window panes of facade materials, repaints them as glass (tint, dirt, streaks, some
blinds and curtains) and writes their reflectivity into alpha (0.6 and above = glass):

```
python tools\glass_textures.py work\MAP1.scrm work\glass --sheet work\glass\sheet_MAP1.png
tse.exe --track work\glass\MAP1.scrm
```

Cockpits (interior camera `--camera interior` or C; drivers in every car): the original game has
an in-car view whose dashboards are pictures (`GAME\COCK0nAH.PKC`, one per car model).
`tools/cockpit3d.py` rebuilds each of them in 3D from the user's copy: the dashboard modelled after
the picture (`tools/dash3d.py`: dash body door to door, binnacle hood, dial tubes with bezels,
faces and glass, vents, knobs, lamps, displays, console, glovebox, door cards; lined up with the
picture from the driver's eye, a real volume from anywhere else), the cabin seen from inside
(pillars, roof, doors, from the body and its window-frame decals),
seats, console, gear lever, rear-view mirror (ray traced), steering wheel with gloved hands, the
driver (helmet, visor, suit) with arms following the wheel, gauge needles driven by speed and
revs, and wipers. The engine loads `<track>_cockpit.bin` next to the track (or `--cockpit FILE`):

```
python tools\cockpit3d.py work\extract MAP1 work\MAP1.scrm work\MAP1_cockpit.bin
python tools\cockpit_check.py work\MAP1.scrm work\MAP1_cockpit.bin work\cockpit_check
tse.exe --track work\MAP1.scrm --camera interior --weather rain
tse.exe --track work\MAP1.scrm --frames 3600 --headless-dump anim.csv --rain-ramp
```

The last line runs the race without window or GPU and writes the followed car's cockpit
animation (steering, needles, wipers, head) for `cockpit_check.py --anim`. Options: `--camera
interior`, `--rain R` (glass only, see below), `--cockpit FILE`, `--interior-fov DEG` (vertical,
default 58), `--cockpit-lod M` (other cars show cockpit and driver within M metres, default 45,
0 = never), `--headless-dump FILE.csv` with `--rain-ramp`.

Near cars (and the interior view) draw the cockpit and driver behind blended glass (Fresnel
reflection, tint; from inside the dashboard reflects in the windscreen); distant cars keep the
shader-only cabin. The weather's rain (`--weather rain`, `--weather-change`; `--rain R` sets a
minimum for the glass only) puts drops on the glass that gather, run back with speed and streak,
and are cleared by the wipers (off / intermittent / normal / fast with the rain); small drops are
beads that darken and catch the sky, large ones (close up) refract what lies behind them. `--rain`
does not wet the road (`--wetness`).
At dusk the instrument lights come on with the headlights: the dial markings glow in each car's
tint (amber, warm white, green, orange-red, cyan), needles glow, gear and indicator lamps and the
displays light up, and one soft instrument light falls on the wheel and the gloves; the dials sit
behind glass. `tools\cockpit_preview.py` renders the driver's view by day and at night on the CPU
(next to the original picture), `tools\dash_analyse.py` measures the pictures.
Plans: `docs/plans/20261129_062830_cockpit.md`, `docs/plans/20261129_163910_cockpit_r2.md`.

### Textures, 3D props and vegetation

HD textures (F8, `--no-hd`): `tools/hd_textures.py` upscales the original textures x4 with
Upscayl (Real-ESRGAN) into `work\MAPn_hd.png` + `.bin` next to the track (demo.bat does it when
Upscayl is in Downloads; the local generation runs it with its pinned backend). With `--detail`
(default 0.6) it adds photoreal detail per material class (asphalt, grass, concrete, stone, metal,
wood, foliage; signs, sky and cars untouched), writes SCHD v2 (class per material) and reflectivity
on polished metal only. The glass pass runs after it:

```
python tools\hd_textures.py work\MAP1.scrm --out work\hd [--base-pack work\MAP1_hd] [--no-upscayl]
python tools\glass_textures.py work\MAP1.scrm work\hd\glass --hd work\hd\MAP1_hd
tse.exe --track work\hd\glass\MAP1.scrm
```

The exporter (`tools/export_track.py`) builds the see-through sprite objects as 3D geometry:
props (`tools/props3d.py`: signs and billboards on legs, lettering, fences and rails, cacti,
the crowd on the stands, lamp posts) and realistic vegetation (`tools/trees.py`,
`tools/veg_export.py`: procedurally grown trees, palms, pines and forest strips in the VEG1
chunk, instanced, swaying in the wind, with GPU grass on the grass materials). The previous 3D
plants stay in the file for `--veg-classic`; `--no-grass` (B) leaves the grass out, the wind
is the weather's (at least the track's sway; `--wind`, V force it), `--check-veg` prints
headless statistics and shot times. Grass reaches the horizon: blades near the road, grass
cards of procedural blades out to 250 m and grass-ground shading beyond; far trees are baked
impostors fading in from the haze, and every LOD change is a short dithered cross-fade (A/B:
`--no-grass-far`, `--no-grass-ground`, `--no-impostors`, `--no-veg-fades`). Re-export a track
after updating the tools (demo.bat exports only a missing `work\MAPn.scrm`).

### Contributed cars and tracks

Besides the original data, the engine loads **content packs**: new cars and tracks made by
contributors as glTF 2.0 models, original work under their own licences, kept in `content/`
apart from the game data. A track pack runs without any game data. How to make, check and
submit one: [docs/CONTRIBUTING_CONTENT.md](docs/CONTRIBUTING_CONTENT.md).

```
python tools/content/make_samples.py              CC0 sample car and track (generated by code)
python tools/content/pack_build.py --all content  check and build every pack -> content\build
tse.exe --track-pack content\build\tracks\cc0_greenhill_ring.scpk
tse.exe --track work\MAP1.scrm --car-pack content\build\cars\cc0_roadster.scpk
tse.exe --check-pack content\build\cars\cc0_roadster.scpk --track work\MAP1.scrm
tse.exe --check-pack content\build\cars\cc0_roadster.scpk --track-pack content\build\tracks\cc0_greenhill_ring.scpk
```

`--car-pack` is repeatable (pack cars take the first grid slots, `--pack-cars-only` all of
them); `--track` with `--track-pack` drives the original cars on a contributed track;
`--check-pack` validates a pack and simulates a race on the CPU without a window.

### Layout

- `src/Device.*`          D3D12 device, swap chain, frame pacing, adapter selection
- `src/Renderer.*`        render targets, scene/sky/blit passes, DLSS dispatch, capture,
                          ray-traced shadows and reflections; `src/RendererDamage.cpp` (deformed
                          cars), `src/RendererVegetation.cpp` (trees and grass),
                          `src/PackTextures.cpp` (content pack texture array)
- `src/StreamlineDlss.*`  Streamline loading, DLSS options, tagging, constants, evaluation
- `src/PostFx.*`          post-processing after DLSS: motion blur, bloom, vignette, grain
- `src/Music.*`           CD and folder music, and FM playback with `src/S1Fm.*` and `src/OplPlayer.*`
- `src/ScreamerScene.*`   original track and cars loaded from `.scrm` (tools/export_track.py);
                          `src/ScreamerReplay.cpp` the recording and replay of a race's frames
- `src/ScreamerCollision.cpp` the cars' collisions: footprints, chassis on the road surface,
                          contact pass in substeps, `Contacts()` events, AI racing manners
- `src/CollisionWorld.*`  walls and road surface from the track mesh (grid, slab tests)
- `src/CarCollision.*`    car-car / car-wall contact solver (impulses on planar rigid bodies)
- `src/KnockProps.*`      knock-over props inside the original drivable area (`src/ScreamerKnockProps.cpp`)
- `src/Contacts.h`        `ContactEvent`, shared with the effects and damage
- `src/Damage.*`          car damage: re-tessellated bodies, dents, broken parts, debris (with
                          `src/ScreamerDamage.cpp`, `shaders/Damage.hlsli`); jet scorch: heat from
                          the Bullet's exhaust in `src/DamageHeat.cpp` (`src/JetScorch.*` its nozzle,
                          `src/ScreamerScorch.cpp` the scene hooks and `--scorch-test`)
- `src/EnvDamage.*`       environment damage: wall marks, deformable wall patches, debris chunks,
                          trample map (with `src/ScreamerEnvDamage.cpp`, `src/RendererEnvDamage.cpp`,
                          `shaders/EnvDamage.hlsl`; `tools/env_damage_preview.py`)
- `src/Vegetation.*`      realistic vegetation data (VEG1), culling, LOD, grass tiles (with
                          `src/ScreamerVegetation.cpp`, `shaders/Vegetation.hlsl`)
- `src/TerrainBlend.*`    soft transitions between ground materials (BLND chunk, tools/terrain_blend.py)
- `src/Surfaces.*`        road surfaces (SURF chunk, tools/surfaces.py): surface table and a
                          surface per track face; loaded and logged, for the vehicle model
- `src/Overlay.*`         HUD (original race-screen art, or a plain fallback), rain and lamp
                          glows, drawn after upscaling
- `src/Effects.*`         car effects on the CPU: smoke, dust, skid marks, sparks, water spray,
                          jet flame (`src/EffectsRenderer.*`, `src/SmokeFlipbook.*`,
                          `shaders/Effects.hlsl`: their passes); `src/TyreContact.h`
- `src/Race.*`            the player's race: countdown, laps, clocks, reset, chase camera, the
                          player's contact response (and the network cars in multiplayer); `src/RaceHud.*` its HUD information (data)
- `src/DrivingChoice.*`   which driving model a race uses (classic S1 or arcade) and why
- `src/ClassicDriving.*`  the classic S1 driving model; `src/ClassicCamera.*` its chase views;
                          `src/ClassicTestDriver.*` the scripted test driver
- `src/PlayerCar.*`       `IDrivingModel`, the arcade driving model, the autopilot
- `src/Road.*`            road model: reference line projection, road extents, surface heights
- `src/Input.*`           keyboard, XInput pad, input scripts
- `src/Installation.*`    the installed root: version staging, checks, activation, rollback, startup
- `src/ContentPack.*`     contributed content packs (`.scpk`, tools/content/pack_build.py)
- `src/TestScene.*`       procedural test track (no game data needed)
- `src/Cockpit.*`         cockpits, drivers and wipers (tools/cockpit3d.py): loading, animation
- `src/VideoWriter.*`     frame capture to H.264 through ffmpeg
- `src/Environment.*`     time of day, weather, wind, look parameters, car light list
- `src/EnvironmentTools.*` lighting / weather options and CPU checks (--env-dump, --sim-only)
- `src/WeatherFx.*`       rain streaks, lamp glow sprites, spray (overlay)
- `src/Frontend.*`        the menus' state machine and screen stack: rows, navigation, the command
                          line of each race (`src/FrontendTest.cpp`: headless tests and previews)
- `src/MenuView.*`        the remaster's menus drawn as overlay HUD triangles (own glyph sets), CPU previews
- `src/MenuInput.*`       menu keys, pad and mouse; `src/Settings.*` settings JSON;
                          `src/ContentIndex.*` the content index; `src/Json.*` JSON reader / writer
- `src/Ghost.*`, `src/Records.*` the remaster's time trial: ghost laps, lap records
- `src/FrontEndPack.*`    the locally generated pack of Screamer 1's front end (`src/FrontEndDiag.*`:
                          its developer diagnostic)
- `src/S1Intro.*`, `src/S1Attract.*` Screamer 1's intro and its attract, end and replay cameras
- `src/S1Menu.*`, `src/S1MenuScene.*`, `src/S1Select.*` the letter-cube pages, the name ring, the
                          track and car rows; `src/S1FrontView.*` their 2D layer; `src/S1RaceCars.*`
                          the HD race cars of CAR SELECTION
- `src/S1RaceEnd.*`, `src/S1Records.*`, `src/S1Replay.*`, `src/S1Attack.*` start lights, end
                          screen and PLAY AGAIN?; race clocks and record tables; the replay; TIME ATTACK
- `src/S1Profile.*`       Screamer 1's own profile; `src/S1File.h` its replay and ghost files
- `src/S1Sound.*`, `src/S1SoundPlay.*` Screamer 1's menu sounds
- `src/Waterfalls.*`      waterfalls found in the mesh (patterns 10 / 11, tools/waterfalls.py) for the
                          effects' mist and spray; `shaders/Water.hlsli` draws the falls and pools
- `src/Flipbook.*`        animated textures' frame tables (tools/flipbook.py), --original-anim
- `src/Net.*`             UDP protocol, host / client session, interpolation, clock sync and relay
- `src/Course.*`          coast-to-coast course logic: legs, forks, clock, checkpoints (frozen)
- `src/CourseScene.*`     the course as a scene: cars on rolling racing lines, legs in stage slots (frozen)
- `src/Staged.h`, `src/StageGpu.*` the course's streamed content: arenas, paged atlas, HD regions,
                          BLAS per slot (frozen)
- `src/RouteMap.*`, `src/RouteArt.*` route map, fork panel, course clock, illustrated maps (frozen)
- `src/RouteSelect.*`     world routes: --route-set NAME / select (selection screen) (frozen)
- `shaders/`              HLSL (compiled to headers by `build.bat`)
- `tools/`                local generation (`s1_generate.py` and its stages) and export tools:
                          safe archive extraction with its LZW decoder, 3D / map / spline / sprite
                          parsers, HD textures, glass, props, trees, HUD art, the S1 front-end pack,
                          track and route builders; the Python tests (`test_*.py`) and native test
                          drivers (`test_*.bat`); `tools/recipes/` the pinned generation recipes
- `tools/content/`        content pack tools: glTF reader, pack builder, CC0 sample generator
- `tests/`                input scripts of the headless player tests; `tests/menu/` menu tests
- `content/`              contributed cars and tracks (each pack under its own licence)
- `game/`                 original game files (user supplied, not part of the project)
- `work/`                 extracted and exported game data (generated, not part of the project)

## Multiplayer

Choose **MULTIPLAYER** on the game selector. These races use the arcade driving
model and do not unlock championship progress. Use the same build and track.

- **Split screen** runs two views of one local race. Player one uses the arrow
  keys. Player two uses WASD or a gamepad. Esc leaves both views together. Two
  renderer instances need more memory and GPU time than a single race.
- **Host a race** opens a UDP lobby. **Join a race** takes the host's address
  and port. The host presses Enter or gamepad Start to begin. Up to seven
  players can race, with AI driving the other cars.
- **Online match** takes a relay address such as `127.0.0.1:27601` or
  `127.0.0.1:27601/team` for a named room. Replace the loopback address with
  the operator's reachable server for remote play. The first player hosts the simulation. The
  countdown starts with two players by default.

### Online rooms and relay operation

Automatic matching and named rooms use standalone Screamer (1995) races.
Screamer 2 and mixed rosters are excluded from both. Use the same build
and track. The relay groups players by protocol version, track hash,
grid size, lap count and room name.

Use up to 24 ASCII letters, digits or hyphens for the room. Matching
ignores letter case. A full or started named room refuses new arrivals.
For automatic matching, remove the slash and room name. Back cancels
edits before you choose **Find a match**. The online address stays in
memory for the current run. Restarting restores the default relay address.
**Join a race** keeps its own saved address.

The operator needs the [relay script](tools/race_lobby.py) from a source
checkout and Python 3.12. Run `python tools/race_lobby.py` for a loopback
test. For private play, use `--bind` and `--port` to select an IPv4
interface and TCP port reachable by the players on a trusted network
or VPN. Keep the process running for the race. No hosted service or
account is included.

The protocol is unauthenticated and unencrypted. A room name is public
to the relay and provides no access control. The relay receives session
and race state without game assets. Keep raw logs and command lines
private. Remove addresses, room names, peer identifiers and track hashes
before sharing diagnostics.

```text
tse.exe --track work\MAP1.scrm --split-screen
tse.exe --track work\MAP1.scrm --host 27600
tse.exe --track work\MAP1.scrm --join 192.168.1.10:27600
tse.exe --track work\MAP1.scrm --match 127.0.0.1:27601/team
```

## Frozen work

Screamer 2, Screamer Rally and SCREAMER WORLD are **frozen** until
Screamer (1995) is complete (issues
[#60](https://github.com/danmigdev/the-screamer-experience/issues/60),
[#61](https://github.com/danmigdev/the-screamer-experience/issues/61)). Their
code and their documentation are kept and still build with the engine, but they are not developed
or fixed unless an issue says so, and the game selector shows them greyed out. What follows
describes them as they were left; none of it is part of the product path.

### Screamer World (frozen)

The SCREAMER WORLD menu (World Tour on the world routes, with the world map; Quick Race on any track
of the three games; Time Trial; MULTIPLAYER) is kept in the code, but the selector does not open it.
World Tour needs every leg of a route, including both branches at each fork; each complete route
is available independently.

Coast to coast (point-to-point route, 5 stages / 15 legs with forks, clock, route map;
`docs/plans/20261129_034516_coast_to_coast.md`): `tools\.venv\Scripts\python tools\route_builder.py
build --maps` makes the legs into `work\agent_coast\legs\` (about 8 min), `tools\route_map.py`
the map; then `tse.exe --course work\agent_coast\legs\course.txt` (Left / Right
pick the arm before a fork; `--route LRRL`, `--seed N`, `--clock-scale X`, `--sim-only S`).
Add `--course-player` to drive with keyboard or gamepad. Steer into the desired arm at the fork.
World Tour from the menu uses these controls by default. Space or gamepad B applies the handbrake.

World routes (USA, Europe from southern Italy, Asia, South America, Africa; 15 legs each from the
roads of Screamer 1, Screamer 2 and Screamer Rally, dressed by the regional scenery kits;
`docs/plans/20261129_123535_world_routes.md`): `python tools\route_builder.py build africa --maps`
(legs into `work\agent_routes\africa\legs\`), `tools\route_map.py africa`, `tools\route_map.py
world`; then `tse.exe --route-set africa` (`usa`, `europe`, `asia`, `samerica`), or
`--route-set select` for the selection screen (Left / Right, Enter).

### Screamer 2 tracks and cars (frozen)

With your own copy of Screamer 2 (1996), `tools/s2/` exports its seven tracks (England,
Columbia, Egypt, California, Finland, Switzerland, The Tunnel; day, and night where the game
has it) with Screamer 2 cars to `.scrm` files the engine loads like the originals. The game
data is only read (nothing in it is run); everything goes to `work\agent_s2\`. Formats, the
track / car inventory and the region notes for the routes:
`docs/plans/20261129_110954_screamer2.md`.

```
set PY=work\agent_s2\venv\Scripts\python.exe        (numpy, pillow, scipy)
%PY% -I tools\s2\s2_extract.py unzip game\Screamer2\Screamer_2_1996.zip work\agent_s2\extract\zip
%PY% -I tools\s2\s2dat.py extract-all work\agent_s2\extract\zip\Screamr2\S2 work\agent_s2\extract\dat
%PY% -I tools\s2\s2_export.py work\agent_s2\extract\dat all work\agent_s2\tracks [--night]
tse.exe --track work\agent_s2\tracks\S2MAP1D.scrm
%PY% -I tools\s2\s2_gpu.py hd %PY% work\agent_s2\tracks work\agent_s2\hd_glass   HD packs (Upscayl) + glass
tse.exe --track work\agent_s2\hd_glass\S2MAP6D.scrm
```

### Screamer Rally tracks (frozen)

The seven stages and five cars of Screamer Rally (1997) from your own CD image (a raw .bin;
plan `docs/plans/20261129_110942_screamer_rally.md`). Tools in `tools/rally/`, outputs under
`work\agent_rally\` (never redistribute them):

```
python -I tools\rally\cdimage.py layout game\ScreamerRally\scrmrlly.bin work\agent_rally         cue sheet
python -I tools\rally\cdimage.py extract game\ScreamerRally\scrmrlly.bin work\agent_rally\extract
python -I tools\rally\rdat.py extract-all work\agent_rally\extract work\agent_rally\dat
python -I tools\rally\export_rally.py work\agent_rally\dat 5 work\agent_rally\scrm\RALLY5_ITALY.scrm
python -I tools\rally\run_tool.py hd_textures work\agent_rally\scrm\RALLY5_ITALY.scrm --out work\agent_rally\scrm
tse.exe --track work\agent_rally\scrm\RALLY5_ITALY.scrm
```

Stages 1..7: Wales, Sweden, China, Canada, Italy, Arizona, Stadium. The exporter repacks the
large Rally textures into the atlas (halving the biggest where needed) and keeps
full-resolution copies in `<track>_fullres`, which `hd_textures.py` upscales, so the HD pack
has every texture at full detail.

## Design history

The plans in `docs/plans/` record why and how each part was built. They are history: older plans
describe states that have changed since, and the per-game Classic / Remastered look switches that
some of them describe were retired in favour of one modern renderer
(`20261129_234500_modern_demo.md`). This README and the
[Screamer 1 flow inventory](docs/S1_ORIGINAL_FLOW_INVENTORY.md) describe what runs today.

Screamer (1995), the current work:
- `20261203_131547_s1_front_inc0_assets.md` (the front end's assets, generated locally) to
  `20261204_083627_s1_front_inc7a_time_attack.md`: the original Screamer 1 flow, increment by
  increment (board card S1-072): the selector and the intro (1), the attract cameras (2), the menu
  scene, sounds and options (3a, 3b), the name, track and car screens and the NORMAL GAME race (4a,
  4b), the start lights, end screen and PLAY AGAIN? (5a), the HUD and the records (5b), the replay
  (6), SPECIAL MODES and TIME ATTACK (7a)
- `20261202_204005_s1_original_driving_model.md`, `20261202_213634_s1_classic_driving_model.md`,
  `20261203_101040_s1_classic_default.md`, `20261203_140729_s1_classic_c7_contacts.md` (the
  classic S1 driving model)
- `20261202_083410_safe_s1_generation.md` (local generation), `20261202_100401_realesrgan_default.md`
  (Real-ESRGAN by default), `20261202_004943_local_asset_distribution.md` (what is generated
  locally), `20261202_012818_local_install_updates.md` (installation and updates)
- `20261129_003644_original_hud.md` (original HUD)

The engine, shared by every game:
- `20261128_203634_screamer_port_renderer.md` (renderer, DLSS),
  `20261128_210608_phase2_data_formats.md` (original data formats),
  `20261128_220405_phase3_visuals_rtx.md`, `20261128_232821_phase4_hd_assets.md` (visuals, HD assets)
- `20261129_003327_physics_collisions.md` (collisions), `20261129_004351_car_damage.md` (car damage),
  `20261129_171411_env_damage.md` (environment damage),
  `20261129_203303_physics_data.md` (cars and road surfaces of the three games, SURF chunk)
- `20261129_002750_player_multiplayer.md` (the player's car; its multiplayer part is frozen)
- `20261129_003010_rt_reflections.md` (ray-traced reflections, glass),
  `20261129_002801_photoreal_textures.md` (photoreal HD textures), `20261129_002758_props3d.md`
  (3D props), `20261129_045907_vegetation.md` (trees and grass)
- `20261129_003618_effects.md` (tyre smoke, skid marks, sparks, jet flame, water spray),
  `20261129_003024_lighting_weather.md` (time of day, car lights, weather, wet driving)
- `20261129_165118_jet_scorch.md` (paint charred and glass smoked behind the Bullet's jet)
- `20261129_173946_postfx.md` (motion blur, bloom, lens effects)
- `20261129_194617_waterfalls.md` (waterfalls and animated scenery; content acceptance remains separate)
- `20261129_062830_cockpit.md`, `20261129_163910_cockpit_r2.md` (cockpits, drivers, wipers)
- `20261129_003528_content_pipeline.md` (contributed cars and tracks)
- `20261129_002900_track_variants.md` (generated tracks)
- `20261129_062200_integration.md` (how the feature branches were merged)

Frozen work:
- `20261129_205634_frontend.md` (the remaster's menus and modes: Quick Race, Time Trial with ghost,
  World Tour)
- `20261129_034516_coast_to_coast.md` (coast-to-coast course), `20261129_123535_world_routes.md`
  (five world routes from the roads of Screamer 1, Screamer 2 and Screamer Rally)
- `20261129_110954_screamer2.md` (Screamer 2), `20261129_110942_screamer_rally.md` (Screamer Rally)

## History

Older states of the product that this README described before:

- Before the original Screamer 1 flow (S1-072), SCREAMER's main page opened the remaster's Quick
  Race and Time Trial, and Esc in a race opened the pause menu. When the original screens first
  returned, Esc went straight to PLAY AGAIN?. The cockpit controls later added a pause menu
  before that prompt. The remaster's main page remains only for content without the front-end pack.
- The first original HUD was drawn before the engine had the game's rules, with approximations (a
  countdown with three splits per lap, start lights green at once). Screamer 1's races now run the
  original's clocks and start lights.
- `demo.bat` ("Play the demo") was once the way to try the engine; the product is `tse.exe`, and the
  batch and Python helpers are developer tools.
- The per-game Classic / Remastered look switches were retired: there is one modern renderer.
- `docs/TODO.md` held an early wish list; its items are now issues on the project board.

## Credits

- Screamer by Graffiti (later Milestone), published by Virgin Interactive Entertainment.
- File-format cross-checks: the documentation of [OpenScreamer](https://github.com/ItsDanik/openscreamer)
  by Danik (`CLAUDE.md`, `docs/NOTES.md`), in particular the spline curve and the material types.
- NVIDIA Streamline / DLSS covered by [third-party notices](THIRD_PARTY_NOTICES.md).
