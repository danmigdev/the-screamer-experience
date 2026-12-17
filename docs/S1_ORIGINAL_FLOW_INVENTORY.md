# Screamer 1 (1995): the original game flow, and where the remaster stands

Board cards: **S1-072** (the whole original Screamer 1 game, running on the TSE engine) and its child
**S1-071** (a top-level game selector, then each classic game's own original menu). This is the first
step of S1-072: an inventory, not an implementation. It was written on 2026-12-03 against `main` at
`70eb5b4`.

## Scope and rules

- **Only Screamer 1.** Screamer 2, Rally, World and all multiplayer are frozen. The S1 NETWORK GAME
  item is shown with its NETWORK NOT FOUND behaviour (owner decision 4), but no network play is built.
- **Behaviour, not code.** OpenScreamer (GPL-3.0, `work/external_refs/openscreamer_upstream/src`) was
  read only as a behavioural reference: its `docs/NOTES.md` sections 10-32 and its port's behaviour.
  Everything below describes screens, flows, timings and assets in this project's own words. No
  routine, control flow or data layout from it, or from the original executables, may be carried into
  product code (see [the distribution policy](DISTRIBUTION_POLICY.md#reverse-engineered-behaviour-owner-rule-2026-12-02-project-wide)).
  Numbers quoted here (timings, speeds, points) are behavioural constants. Each one must go into the
  implementing card's specification with its evidence before it is used.
- **Original structure, our GPU renderer (owner, 2026-12-03).** Every original screen (intro,
  attract race, menus, selection screens, end screens and the rest) keeps the original's structure,
  flow, timing and look. It runs on our GPU renderer with its effects. The original
  320x200/640x400 palette framebuffer is never shown as a flat picture. Whatever the original draws
  in 3D (the letter-cube menu scene, the attract race, the track and car models on the selection
  screens) is rendered by our engine, with HD textures from the local generation and with lighting,
  ray tracing and post effects where they fit. Fonts, sprites and panels are drawn at display
  resolution in their original placement and look. Section 3 maps every screen onto the engine.
- **Assets are the user's own.** Every asset named here lives in the user's original containers and is
  read or generated locally at run time. None of it is embedded or committed. That includes the credits
  text, the logos and the menu words.
- **Evidence.** The original data was read in `work/extract/*` and `game/Screamer/SCREAMER/*`.
  Screenshots of the real original came from DOSBox, running the hi-res program STARTH.EXE at 640x400:
  `work/agent_s1_runtime/20261202_2345/logs/*/shots/nav_00_intro.png`, `nav_01_main_menu.png`,
  `nav_02_name.png`, `nav_03_track.png`, `nav_04_car.png` and `end.png`. The remaster's sources are
  cited as `file:line` on `main`. Working notes and local renders (never committed) are in
  `work/agent_s1_flow/20261203/`.

## Status key

| Status | Meaning |
|---|---|
| **PRESENT** | It exists in the remaster and behaves like the original (HD presentation allowed). |
| **PRESENT-DIFFERENT** | Something does this job in the remaster, but not the way the original does. The entry says how. |
| **MISSING** | Nothing in the remaster does this. |

**Totals: 72 items. 32 PRESENT, 28 PRESENT-DIFFERENT, 12 MISSING** (after increment 7a, 2026-12-04; after increment 6: 32 / 27 / 13;
after increment 5b: 28 / 29 / 15; after increment 5a: 27 / 29 / 16; after increment 4b:
23 / 32 / 17; after increment 4a: 21 / 33 / 18; after increment 3b: 20 / 32 / 20; after increment 3a: 17 / 34 / 21; after increment 2: 10 / 34 / 28; after increment 1: 8 / 34 / 30; the first inventory had 5 / 34 / 33).

What is PRESENT is the race screen and the classic driving core: the HUD, the checkpoint clock, the
instruments, the grid revving and the race music. Most of the PRESENT-DIFFERENT entries come from one
fact: today the remaster's front end is its own modern menu (Quick Race, Time Trial, Options), not
the original's. Almost everything before the green light and after the finish line is MISSING.
(Status note, increments 1-7a: the intro, the menus, NORMAL GAME's screens, the start lights, the end screen, the end
camera, PLAY AGAIN?, the race HUD and its clocks, BEST LAP, the records with VIEW RECORDS, the replay and the kept replays, the
SPECIAL MODES page and TIME ATTACK now follow the original; CONE CARNAGE, SLALOM, the championship and the race sounds are what
remain; see the rows. Until increment 5b rows R5,
R7 and R8 were marked PRESENT although the installed product drew the remaster's fallback HUD: its art came only from the
developer tool.)

---

## 1. The original flow, end to end

The original program has one outer loop. It runs the **intro (attract) sequence**, then the **menu**.
It goes back to the intro whenever the menu's first page is left alone, and it keeps going until the
player quits.

```
 1 Boot: data and CD check, settings/progress file loaded, music driver up
 2 INTRO / ATTRACT (one sequence, no separate video)
     a real race of the AI cars, no player, on the next track of a 6-track rotation
     trackside cameras that follow one car at a time ("the flyby"), engines and scenery sounds
     over it: Virgin logo + PRESENTS -> A [Graffiti logo] PRODUCTION -> SCREAMER logo + credits
     a key: 1 s fade -> menu      credits finished: fade -> menu
 3 MENU (one 3D scene of letter cubes over a still picture)
     MAIN: NORMAL GAME | CHAMPIONSHIP | SPECIAL MODES | NETWORK GAME | OPTIONS
       30 s untouched on MAIN -> back to 2 (on the next track)
     OPTIONS: DETAIL | DIFFICULTY | LAP NUMBER | SPEECH | MUSIC | VIEW RECORDS -> track list -> records
     NORMAL GAME   -> ENTER YOUR NAME -> TRACK SELECTION -> CAR SELECTION -> 4
     SPECIAL MODES -> TIME ATTACK (NEW | RESUME) | CONE CARNAGE | SLALOM -> name -> track -> car -> 4
     CHAMPIONSHIP  -> NEW -> name -> car -> league stages ... | RESUME -> the stage of the lost race
     NETWORK GAME  -> NETWORK NOT FOUND (without a network)
     typed cheat words are caught on any menu page
 4 LOADING: the track's picture + LOADING
 5 RACE: 0.5 s fade in -> start lights (6 s) -> race -> end screen (5 s)
     P: CD player screen      ESC: PLAY AGAIN?
 6 AFTER THE RACE
     normal game, finished: records entered -> full REPLAY on trackside cameras -> PLAY AGAIN?
     special modes: PLAY AGAIN? (no replay)
     championship: standings / next stage / congratulations / LOSER!!
     PLAY AGAIN YES: the same race again (no loading screen)   NO: back to the menu
```

The owner's phrase "intro with the Graffiti logo, the track flyby, the attract race" names this single
attract sequence. The original has no separate video and no camera fly-through of an empty track. It
has the logos and credits laid over a live AI race, which trackside cameras film car by car. The owner
confirmed this reading (section 6, decision 1).

---

## 2. Inventory

Each entry gives what the original does, what it needs (container / member), its timings and inputs,
and the remaster's status with its source location.

### 2.1 Boot and loading

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| B1 | **Start-up check.** Checks for the CD. Shows the disc texts (NO DISK, PLEASE EJECT / INSERT DISK, INSERT SCREAMER DISK, PLEASE WAIT) when it is missing or swapped. | `DATA/LOCAL.DAT` GAME.TXT lines 16-18, 23-24 | **PRESENT-DIFFERENT.** The native installation validates the installed version and its content (`src/Installation.cpp`; `tse.exe --install-check`). There is no disc check and none is wanted. |
| B2 | **Settings and progress file.** One file holds the last car and track, the player's name, the options, the championship state, the unlock level, the Bullet flag, the radar zoom, the attract-track counter, the CD/FX/music volumes and the record tables. It is loaded at boot and saved on change. | `CONFIG/CHOICE.DAT` (written by the game; absent on a fresh copy) | **PRESENT-DIFFERENT.** `settings.json` (`src/Settings.cpp`) stores modern options and the last track and car per game. `records.json` (`src/Records.h:1-41`) stores one best lap and race per track and car. There is no Bullet flag, championship state, radar zoom or the three volumes. Screamer 1's own profile (`s1_profile.json` next to the settings, `src/S1Profile.h`; a fresh one, owner decision 5) holds the attract-track counter (increment 2), the OPTIONS (increment 3), the player's name (fresh GRA) and the unlock level (fresh three tracks; increment 4a), the last car and track (4b) and the record tables (fresh, increment 5b). |
| B3 | **Setup program.** SETUP.EXE (outside the game) chooses the sound card and music device and maps the six controls (accelerate, brake, left, right, gear up, gear down; keyboard or joystick, with calibration). The game has no controls screen. | `SETUP.EXE`, `CONFIG/SETUP.DAT` (CTRL/SOUND/MAIN pictures, SETUP.FNT/SPR/TXT, FX_TEST.RAW, MIDITEST.HMP), `CONFIG/CONTROLS.CFG`, `DEFCTRL.CFG` | **PRESENT-DIFFERENT.** The shared Options cover graphics, audio and controls (`src/Frontend.cpp:739-821`). The controls are fixed and only listed (`:784-796`); only the pad dead zone is stored. `CONTROLS.CFG` is not read. This is the shared modern Settings entry of S1-071, so no S1-specific screen is needed. |
| B4 | **Two programs.** STARTL.EXE runs the 320x200 set (`*L` files) and STARTH.EXE the 640x400 set (`*H` files, the same layout doubled). | every `*L` / `*H` member | **PRESENT-DIFFERENT, by design.** The remaster always presents in HD from the H set, upscaled (the HUD uses `GAMEH.*`). |
| B5 | **(New) game selector.** The original has none. S1-071 option B asks for Screamer 1 / Screamer 2 / Screamer Rally / Screamer World plus one shared Settings entry. | none | **PRESENT** (increment 1, 2026-12-03). The selector lists SCREAMER, SCREAMER 2 and SCREAMER RALLY (both greyed while frozen), SCREAMER WORLD (the current menu, which now holds MULTIPLAYER), SETTINGS and QUIT. SCREAMER boots the original intro. |

### 2.2 Intro and attract sequence

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| I1 | **Attract race.** A real race is set up with no player: every opponent drives, with props and moving scenery, on the track named by a counter. The counter steps through tracks 1-6 and moves on by one each time the menu is entered (the DOSBox capture shows the night track). It uses NORMAL difficulty and no cheats. The picture and sound fade in over 0.5 s, and the cars set off as soon as the picture is fully up, with no start lights. | `GFX/MAPnH.DAT` (track, cars), `DATA/MAPn.DAT` (OPP racing lines, MAPnB.DTR, props, ANM), counter in CHOICE.DAT | **PRESENT-DIFFERENT** (increments 1-2). SCREAMER and every idle return run the intro over an AI race with no player on the rotation's track (`Frontend::LaunchS1Attract`): Screamer 1's profile keeps the counter, a fresh profile starts on track 1 and each attract moves it on (measured: the boot attract of a fresh copy on MAP1, the next one on MAP2); the installed tracks are offered in that order, so with MAP1 alone every attract runs on MAP1. The picture fades in over 0.5 s and the cars set off when it is up. The full installation rotates through six forward circuits with surface animation and moving scenery. See the [layout checks](plans/20261217_010058_environment_checks.md). Different: the remaster's racing-line AI (R11), no difficulty file, the track's own sky and weather. |
| I2 | **Attract cameras (the "flyby").** Each car has its own trackside camera: the post nearest to it from the track's camera-post list, turned to look at it. A code on each post says whether the camera always closes in (to about 1500 units), closes in only while the car moves away, or only while it comes nearer. Every 10 s the shot passes to the next car that sits at a different post. A change of close-in at the same post is a smooth fly-across, not a cut. | `DATA/MAPn.DAT` MAPnCAM.SPL | **PRESENT** (increment 2). `src/S1Attract.*` films the attract race from the track's posts (`MAP1_cameras.json`, generated from the user's MAP1CAM.SPL), with the rules measured on the original under DOSBox: each opponent's camera on its nearest post, closing in by the post's code to 1490 units from the car; the filmed car changes every 10.02 s (first at 9.38 s) to the next of the nine opponents at another post (the tenth grid slot is never filmed), and the picture hands over at the next cut; every post change is a cut (the DLSS/TAA history restarts); a close-in change at the same post flies across (0.95 per 1/50 s). The original lens (focal 256 of 400 lines, the car 65 % down), Hor+ on wide screens. The engine's AI keeps its own pace, so the shots follow the original's rules, not its exact race. |
| I3 | **Logos.** Block 1 shows the Virgin Interactive logo at the top with "PRESENTS" under it. Block 2 shows the **Graffiti** logo between "A" and "PRODUCTION". From block 3 on, the SCREAMER logo stays at the top. Each logo slides in from the left with an eased motion and slides out to the left when its block leaves. | `GFX/GRAF.DAT` LOGOH.SPR / LOGOL.SPR (3 sprites: Virgin 100x120, Graffiti 234x95, SCREAMER 320x57 in the L set) | **PRESENT** (increment 1). The logos come from the HD pack at the positions measured on the original, and slide from and to the real screen edges in widescreen. |
| I4 | **Credits.** 18 text blocks (PRESENTS, A ... PRODUCTION, COPYRIGHT 1995, then director, producer, programmers, art, road and car design, music and sound effects). Each block stays 4 s. Its lines slide in from the right, 20 rows apart, in the attract font, then leave to the left, and the next block starts as they pass. After the last block the sequence fades out (1 s) to the menu. | `DATA/LOCAL.DAT` ATTR.TXT (blocks split by `#`), `GFX/GRAF.DAT` ATTRH.FNT / ATTRL.FNT | **PRESENT** (increment 1). The credit blocks follow the measured timings: a block period of 5.04 s over 19 blocks, lines in from the right edge, out to the left, and a 1 s end fade. |
| I5 | **Attract sound.** The title song plays (song slot 0 = CD audio track 02). The opponents' engines and the scenery sounds are heard from the camera, with Doppler shift and stereo pan. | CD track 02 (or `DATA/MUSIC.DAT` fallback), `DATA/SOUND.DAT` engine and scenery samples | **PRESENT-DIFFERENT.** The backdrop plays the title slot, CD track 02 (`src/Music.cpp:31-33`, `src/main.cpp:1221-1222`). There are no engines or scenery sounds (the remaster has no sound effects). |
| I6 | **Skipping.** ESC, ENTER, SPACE or a joystick button starts a 1 s fade of picture and sound, then the menu opens. The same key handler also takes M (steps the radar zoom setting) and P (opens the CD player screen). | none | **PRESENT-DIFFERENT** (increment 1). ESC, ENTER, SPACE and the pad start the 1 s fade of picture and music, then the S1 main page opens. M and P do nothing yet. |
| I7 | **Return to attract.** The main menu page, left untouched for 30 s, goes back to the intro (on the next track of the rotation). | none | **PRESENT** (increment 2). Measured on the original's palette: 29.8 s after the page's 1.6 s fade-in, a 0.5 s fade to black, then the next attract fades in. The S1 main page does the same (`Frontend::Tick`); any input starts the idle time again, the fade-out takes no input, other screens never time out. |

### 2.3 The menu scene (shared by every menu screen)

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| M1 | **Letter cubes in one 3D scene.** Every menu screen is one 3D scene drawn over a still, darkened picture. Each menu word is a row of cubes, one letter per cube, and the letter texture has one frame per character: the front is the bright half, the back the dim half. The chosen line's cubes face the camera. The other lines are turned round to show their dim side. All the cubes ripple gently. Entering a page, the letters fly in from scattered starting points within about a second. Changing page or option, the cubes turn away and the new words appear as they come round. | `GFX/MENU.DAT` ALETTER.3DX, MENU.MLB (letter material), MENU.COL; `GFX/GRAF.DAT` MENU1H.PCX (pages), MENUH.FNT; `DATA/LOCAL.DAT` MENU.TXT | **PRESENT** (increment 3a). The S1 menu pages run as one engine scene (`--s1-menu`, `src/S1MenuScene.*`): every word a row of the pack's letter cubes (ALETTER with its HD texture, one cube per letter, the space too) at the measured places (rows 768 units apart around y -608, letters 640 apart), the chosen line on its bright face, the others turned half round to their dim face, all rippling in depth as measured (150 units; 0.670 s with a wave over the page, the chosen line 2.675 s in phase); a line change turns both lines in 0.25 s, a value change turns the line a quarter round and back with the new word; a page flies in in about 0.93 s in the two measured styles, alternating (the page as a block spiralling in from far behind; each line as an arc from in front). The camera is the original's (z 4100, focal 256 of the 400 lines, the 640x400 frame's tall pixels, Hor+). The MENU1H picture with its side extensions is a screen backdrop behind the cubes. The textures are unlit (the original's colours), with bloom on the white letters, motion blur, and a DLSS/TAA reset when a page appears (`src/S1Menu.*`, measured on the original under DOSBox). |
| M2 | **Screen changes.** The palette fades to black (about 0.5-0.7 s) with the scene standing still, then the new screen fades in (pages more slowly, about 1.7 s). Leaving the pages, the camera also pulls back and rolls. | as M1 | **PRESENT** (increment 3a). Measured: no palette fade between the pages (the old cubes vanish, the new page flies in); from outside the pages (the intro, back from a game screen) a 1.6 s fade-in; leaving the pages for a game screen the camera pulls back (z 4100 + 19590 (1 - e^(-t/0.523))) and rolls at 180 degrees/s while the picture fades out in 0.5 s; the idle return fades only. The fades are display-space multiplies of the final image, overlay included. |
| M3 | **Main-page logos.** The two SCREAMER logo sprites slide in from the left at two speeds (about 350 and 700 px/s in the low set). | `GFX/GRAF.DAT` MENUH.SPR sprites 14-15 | **PRESENT** (increment 3a). MENUH.SPR/15 at 700 and the band MENUH.SPR/14 at 1400 units/s, constant speed, both at rest 1.063 s after the page opens from outside (measured), from the real left screen edge (on screens wider than 16:9 the first logo arrives up to 0.11 s later); the band's speed lines reach the screen edges. |
| M4 | **Menu sounds.** A short sample marks each action: line up or down, an option changed, a page opened, an item that starts a game, a car or track left or right, a name letter moved, a record row moved, and a cheat accepted. | `DATA/SOUND.DAT` MENU1-9.RAW; `DATA/GEN.DAT` MENU.DTR (SOUND_FX: volume, pitch, pan) | **PRESENT** (increment 3b). Measured on the original under DOSBox (its own recording of its mixer, 88 keys): MENU1 a page opens or ESC brings one back, MENU2 a line moves (none at the ends), MENU3 an OPTIONS value, MENU4 the pages left for a screen (NORMAL GAME, a track's records), MENU5 a record row, MENU6 the name's letter position, MENU7 a track or car left / right, MENU9 a cheat; LEFT / RIGHT on the pages, NETWORK GAME, the alphabet turn, ENTER on the selection screens, ESC from the track and car screens and every key at the end of a list are silent; MENU8 was not heard (increment 4a measured the name ring's and the track row's again). Each at its own 11025 Hz, centred, at the CD music's level. The S1 pages play them (`src/S1Sound.*`, the front end's sound events) through the music player's mix under the menu song at the shared volume, with a peak limiter (no clipping); the name ring and the track row play theirs since increment 4a, the car row its MENU7 since increment 4b (measured again: every move, nothing else); the later screens' actions are mapped and tested for increments 4b-8; increment 7a measured SPECIAL MODES' page and TIME ATTACK's NEW / RESUME (MENU1 opening and back, MENU2 their lines, MENU4 NEW, RESUME and CONE CARNAGE leaving the pages) and plays them. |
| M5 | **Menu music.** Song slot 1 = CD audio track 03, looped, from the moment the menu opens. | CD track 03 (or MUSIC2.HMP) | **PRESENT.** The S1 menu session plays song slot 1 (CD track 03) from the moment the menu opens, through its pages and the interim race setup (`Frontend::BackdropRequest`, `--music-slot menu`), unless the S1 OPTIONS' MUSIC is OFF (increment 3b, P6). Without the CD image the shared music setting plays until the FM music (increment 10, A2). |
| M6 | **Menu input.** UP, DOWN, LEFT, RIGHT, ENTER and ESC, or the joystick. Lists do not wrap round. ESC goes back one page; on the main page it leaves the game (to confirm in DOSBox). | none | **PRESENT** (increment 3a). UP, DOWN, ENTER, ESC and the pad; LEFT and RIGHT do nothing on these pages (measured); the lists stop at both ends; ESC goes back one page (OPTIONS, SPECIAL MODES and CHAMPIONSHIP's NEW / RESUME to the main page, TIME ATTACK's NEW / RESUME to SPECIAL MODES, on the item that opened them; increment 7a measured the special modes'); on the main page it returns to the game selector (the remaster's "quit to DOS"). No mouse on these pages, as the original. |

### 2.4 Menu pages and items

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| P1 | **MAIN page:** NORMAL GAME, CHAMPIONSHIP, SPECIAL MODES, NETWORK GAME, OPTIONS (DOSBox `nav_01_main_menu.png`). | MENU.TXT lines 1-5 | **PRESENT** (increment 3a). The five lines of the user's MENU.TXT as the letter-cube page. NORMAL GAME leaves the pages (pull-back, fade) for the original's name, track and car screens (increments 4a-4b, G1); SPECIAL MODES opens its page (increment 7a, P7). |
| P2 | **OPTIONS: DETAIL** LOW / MID / HI (default HI). It sets how far the game draws, and LOW also drops moving scenery. | MENU.TXT 6-8 | **PRESENT-DIFFERENT** (increments 3a-3b). DETAIL LOW / MID / HI on the OPTIONS page (ENTER: HI -> LOW -> MID, measured), kept in Screamer 1's profile. Measured (guest memory at a HI race on MAP1): the far depths 27808 / 27808 / 43808 units (108.6 / 108.6 / 171.1 m), behavioural constants of the original's engine (its programs hold them as one per-level table; no data file of the user's originals does), kept as documented constants. The S1 races started from the pages draw to 108.6 m at LOW and MID (`--view-distance`: track, props, cars, trees and grass cut along the view axis, the sky beyond); HI keeps the engine's full drawing (the default race unchanged). LOW suppresses moving models. MID uses the measured depth for them. HI draws moving models out to the same far plane as static geometry, including in the mirrors. The modern quality presets stay in the shared Settings (decision 7). |
| P3 | **OPTIONS: DIFFICULTY** ROOKIE / NORMAL / PRO (default NORMAL), plus AFTERBURNER once unlocked. It picks the track's data file A, B, C or E: the opponents' pace and top speed, and the checkpoint bonus time (Palm Town: 50 / 40 / 35 s). Above PRO every opponent drives the Bullet. | MENU.TXT 9-13; `DATA/MAPn.DAT` MAPnA-E.DTR | **PRESENT-DIFFERENT** (increments 3a-3b). DIFF. ROOKIE / NORMAL / PRO on the OPTIONS page (ENTER: NORMAL -> PRO -> ROOKIE, measured; AFTERBURNER locked), kept in the profile as the file's letter (A / B / C; issue #84: a profile with an older value returns to file B, the rest kept). The S1 races from the pages take the file (`--difficulty`): the classic checkpoint clock its bonus (A / B / C), the remaster's AI its pace on top speed and acceleration: the file's mean OPPONENTS max_spd and accel over file B's, read from the user's files by the local generation (`MAP1_drive.json` version 4, `opponents`; on MAP1 ROOKIE 0.939 / 0.636, PRO 1.123 of NORMAL's top speed; NORMAL measured: the opponents accelerate at file B's rows within 0.3 %; PRO's faster acceleration is already the remaster AI's own launch; older driving data without the field: every difficulty at NORMAL's pace). Different: the AI is the remaster's racing-line AI; the per-car rows, catch-up and lap-marker pace wait for the original-AI card (R11). |
| P4 | **OPTIONS: LAP NUMBER** 3 / 5 / 10 / 25 (default 3). It is a global option, and only 3-lap totals enter the records. | MENU.TXT 14-17 | **PRESENT** (increments 3a-3b). LAP NUMBER 3 / 5 / 10 / 25 on the OPTIONS page, kept in the profile; NORMAL GAME's race (today the remaster's quick race reached from the page) runs that many laps (its setup shows them); SPECIAL MODES' time trial keeps its own laps, as the original's special modes. Only 3-lap totals enter the records (increment 5b, measured). |
| P5 | **OPTIONS: SPEECH** ON / OFF (the commentator). | MENU.TXT 18-19 | **PRESENT-DIFFERENT** (increment 3a). SPEECH ON / OFF on the OPTIONS page, kept in the profile (its value sound, increment 3b); there is no commentary yet (R14, increment 9). |
| P6 | **OPTIONS: MUSIC** ON / OFF. | MENU.TXT 20-21 | **PRESENT** (increments 3a-3b). MUSIC ON / OFF on the OPTIONS page, kept in the profile. Measured: OFF does not stop the song already playing (the menu song went on through OFF / ON / OFF); OFF silences the music of every S1 session started after it (the menu's next session, the intro, the races from the pages); the menu sounds still play. The shared AUDIO page keeps its own choice for the other games. |
| P7 | **SPECIAL MODES page:** TIME ATTACK, CONE CARNAGE, SLALOM. | MENU.TXT 29-31 | **PRESENT-DIFFERENT** (increment 7a), as measured on the original under DOSBox: the main page's SPECIAL MODES opens the letter-cube page of the user's three words with MENU1 (between the pages: no pull-back), its lines MENU2 (silent at the ends), the page keeps its line, ESC back to the main page on SPECIAL MODES (MENU1); TIME ATTACK opens its NEW / RESUME page (P8, G3). Different: CONE CARNAGE and SLALOM (the original leaves the pages for the name ring, MENU4) are not shown until increment 7b brings their prop layouts (G4, G5): the page offers TIME ATTACK alone (owner decision 9). The [#135 observations](plans/20261217_131930_special_mode_observations.md) confirm that the original also retains the selected line after leaving the name ring or declining retry in G4 and G5. |
| P8 | **NEW / RESUME pages** for the championship and for time attack. | MENU.TXT 25-28 | **PRESENT-DIFFERENT** (increments 3a, 7a). CHAMPIONSHIP opens its NEW / RESUME page as the original (measured); its items wait for the championship (increment 8). TIME ATTACK's page (increment 7a, measured): MENU.TXT's second NEW / RESUME with MENU1, its lines MENU2, its chosen line kept from one visit to the next, ESC back to SPECIAL MODES on TIME ATTACK (MENU1); NEW and RESUME leave the pages (MENU4, the pull-back and fade) for the name ring, whose ESC comes back to NEW / RESUME (MENU1). |
| P9 | **NETWORK GAME page** (NET GAME, SERIAL GAME). Without a network the main page blinks NETWORK NOT FOUND at the bottom. | MENU.TXT 23-24, 50-56; `GFX/GRAF.DAT` NETH.PCX | **PRESENT** (increment 3a) for the original without a network: NETWORK GAME blinks NETWORK NOT FOUND (MENUH.FNT/0, ramp 2 of the page palette, at the measured place) 0.79 s on / 0.50 s off until the next key. The network pages themselves stay frozen. |

### 2.5 Name, track and car selection; loading

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| S1 | **ENTER YOUR NAME** comes before *every* game (normal, special modes, championship). 26 letter cubes stand in a ring. Each drops in with a bounce, slightly after its neighbour. The camera walks round the ring to the chosen letter, which tilts to face it. UP and DOWN move between the three letter positions. LEFT and RIGHT turn the alphabet (one alphabet position shared by all three letters). The name is drawn in the centre with an underline under the current position. The default name is GRA. ENTER goes on and ESC goes back (DOSBox `nav_02_name.png`). | `GFX/GRAF.DAT` MENU2H.PCX, MENUH.FNT; `GFX/MENU.DAT` ALETTER.3DX; MENU.TXT 47; sounds MENU6.RAW, MENU1.RAW | **PRESENT** (increment 4a; TIME ATTACK's NEW and RESUME reach it since increment 7a, measured: its ESC back to NEW / RESUME; CONE CARNAGE, SLALOM and the championship in increments 7b and 8). The ring in the menu scene (`src/S1Select.*`, `src/S1MenuScene.*`), as measured on the original under DOSBox: 26 cubes on a 3500 ring, dropping in from 2900 / 2400 up in arcs of 0.9 s (each 0.4 of the one before less 96), 0.0408 s apart from A; the camera at 4500, 1800 up, 35.9 degrees down, walking 8 letters a second in a straight line from letter to letter (a held key walks on); the chosen letter turning to the camera at the pages' turn rate. LEFT / RIGHT turn the ring (round past A and Z, silent) and put its letter at the position; UP / DOWN move the position (MENU6, no wrap), the ring staying on its letter. The title, the letters and the dash in the menu fonts at the measured places over MENU2H. ENTER keeps the name in Screamer 1's profile (fresh GRA) and goes on (silent); ESC goes back to the main page (MENU1), the name kept. |
| S2 | **TRACK SELECTION.** All the tracks' 3D preview models stand in a row, each slowly turning. LEFT and RIGHT slide the camera to the next one (the next press is taken only once the slide is mostly done). Blue arrow sprites mark the directions, and the track name sits under the model. Only the unlocked tracks can be chosen, and NEW TRACK AVAILABLE blinks the first time a new one appears. ENTER goes to the cars and ESC back to the name (DOSBox `nav_03_track.png`). | `GFX/MENU.DAT` AMAP1-6.3DX (up to about 2300 vertices each); `GFX/GRAF.DAT` MENU3H.PCX, MENUH.SPR 0-3; MENU.TXT 32-37, 46, 53; LOCAL TRACKDAT.TXT (the 12 names, reversed ones spelt backwards) | **PRESENT-DIFFERENT** (increment 4a). The row in the menu scene as measured on the original: the profile's unlocked tracks (a fresh one three; the locked ones never in reach or in view), their AMAPn maquettes 40000 apart, turning together (8 s a turn, from a quarter turn each time the screen opens), the camera 4800 up, 35.9 degrees down, sliding to the next in 1.053 s (quartic ease-out); LEFT / RIGHT MENU7, no wrap; the arrows (MENUH.SPR/0-1, the side pressed lit with /2-3 for 0.4 s) and the user's TRACKDAT.TXT name over MENU3H. ENTER opens CAR SELECTION (increment 4b, S3). Different: a track that is not installed is not shown (owner decision 9, increment 7a: with MAP1 alone the row holds one track and no arrow); a press during the slide's first 0.4 s is not taken (the gate is inferred: the original's could not be measured); NEW TRACK AVAILABLE comes with the championship (increment 8). |
| S3 | **CAR SELECTION.** All the cars stand in a row, turning, and the camera slides between them. Each shows its name, AUTOMATIC or MANUAL TRANSMISSION, MAX SPEED in km/h, and GRIP and ACCELERATION as 5-step bars (DOSBox `nav_04_car.png`). ENTER starts loading and ESC goes back. | `GFX/MENU.DAT` AAUTO00-06.3DX, ASHADOW.3DX; `GFX/GRAF.DAT` MENU4H.PCX, MENUH.SPR 0-13 (arrows, bars), 16-28 (car side views); LOCAL CARDAT.TXT, MENU.TXT 38-45 | **PRESENT-DIFFERENT** (increment 4b). The row in the menu scene as measured on the original under DOSBox (its car records, camera block, framebuffers, DAC and audio): the user's CARDAT.TXT entries 4000 apart along -x at depth 2900, all turning together at a quarter turn a second from 512 of 2048 (the screen's first frame), the camera block at (-4000 k, 500, 4100) looking down 22.5 degrees with the race projection's eye 128 units behind it, sliding to the next car as the track row (1.053 s quartic ease-out); LEFT / RIGHT MENU7, no wrap, a second press 0.12 s after a move and a held key's repeats not taken (silent); the name, AUTOMATIC / MANUAL TRANSMISSION, MAX SPEED with the speed and KMH, GRIP and ACCELERATION with their 5-step bars (MENUH.SPR/4-13) and the arrows at the measured places over MENU4H (every ink box within a unit); ENTER (silent) starts LOADING, ESC (silent) the track row; the profile keeps the last car (`src/S1Select.*`, `src/S1MenuScene.*`, `src/S1FrontView.*`, `src/Frontend.*`). **Owner decision 6:** the HD race cars of the track's content (`src/S1RaceCars.*`), lit as in the race (ray-traced shadows and the paint's reflections, bloom; that screen only), their silhouettes within 1-3 units of the original's menu car at the same angles. Different: the manual entries show their model's first paint job (the content's HD pack has the race cars' first paint jobs only: an open point for a content recipe); the cars that cannot be driven today are not shown (owner decision 9, increment 7a: today the Shadow automatic alone; S4, S5); the gate's length beyond 0.12 s is inferred (0.4 s, the track row's). The original draws no ground shadow under the car (measured), nor does the remaster. |
| S4 | **Car roster.** 13 cars: six models (Shadow, Tiger, Hammer, Rising Sun, Panther, Yankee), each as an automatic with its first paint job and a manual with its second, plus the Bullet (locked). | `GFX/MAPnH.DAT` AUTO00-06.3DX (paint job = texture frame), `DATA/GEN.DAT` CARS.DTR, `GFX/GAME.DAT` COCKnnA/B (one dashboard per paint job) | **PRESENT-DIFFERENT.** Since increment 4b CAR SELECTION shows the original's row: the user's CARDAT.TXT entries before the Bullet (twelve on a fresh profile, measured; the Bullet locked, never in reach), entry k on model k / 2. A car can be raced when its HD race model is in the track's installed content, the track has classic driving data and the car is an automatic: on the installed product (MAP1 with the Shadow only, installed `_tse_index.json`) the Shadow automatic; since increment 7a the others are not shown (owner decision 9; until then they were refused with a short line). The race content holds all seven models (the opponents drive them); developer exports list them all. Second liveries: not in the race content's HD pack yet (the manuals show the first). |
| S5 | **Manual gearbox.** Manual cars change gear with the gear-up and gear-down keys, one gear per press. | CARS.DTR shift mode; CONTROLS.CFG | **MISSING.** The classic model has no gear keys yet (`src/ClassicDriving.h:43-44`); no behaviour of the original's manual gearbox has been measured. Since increment 4b the manual cars stand in the car row and are refused with the remaster's line MANUAL GEARBOX NOT AVAILABLE. |
| S6 | **LOADING screen.** The track's own loading picture with its palette and LOADING centred in the menu font, with no fade (the race fades in from it). A reversed track shows the forward track's picture. It is not shown for PLAY AGAIN. | `GFX/GRAF.DAT` LOAD1-6H.PCX, MENUH.FNT; MENU.TXT 47 | **PRESENT** (increment 4b), as measured on the original (its DAC and frames under DOSBox): ENTER on the car shows the track's LOADnH picture with its side extensions at once (no fade into it) with LOADING in MENUH.FNT/3 through ramp 0 of the picture's palette at the measured place (the menu session's last frame, `ScreenId::S1Loading`); it stays up while the race loads and until the race's first frames are steady (`S1RaceStart`), then it fades out over 0.5 s and the race fades in over 0.5 s, picture and music (R1), the race's clock starting with it (`--s1-race-start`). Reversed layouts use the paired forward picture. PLAY AGAIN? YES shows no LOADING (increment 5a: black until the race is ready, then its fade-in). |

### 2.6 The race

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| R1 | **Fade in and out.** Every race start (first start, PLAY AGAIN, replay, attract) fades picture and volumes up over 0.5 s, and leaving a race fades them down over 0.5 s. | none | **PRESENT** (increments 1, 4b, 5a). The attract race fades in over 0.5 s (increment 1); NORMAL GAME's race fades in over 0.5 s after its LOADING picture's 0.5 s fade-out, picture and music, its clock with it (display space, `S1RaceStart`, 4b); leaving it through PLAY AGAIN? (YES, NO, ESC) fades picture and music down over 0.5 s, and YES's same race fades in over 0.5 s from black without LOADING (increment 5a, measured: the DAC's linear 0.5 s). The replay's too (increment 6, measured: the race's 0.5 s fade-out after the end screen, the replay's 0.5 s fade-in; a kept replay's after its LOADING, its way out 0.33 s after ESC or its end). Measured under DOSBox: the CD song is not faded (it stops when the race is left); the remaster fades the music with the picture. |
| R2 | **Grid.** Nine opponents and the player, on the racing lines' start points. The player starts behind the opponents (place 10 at the start). | `DATA/MAPn.DAT` MAPnOPP.SPL | **PRESENT** for Screamer 1's NORMAL GAME (increment 4b): nine opponents and the player in the last grid slot, on the last racing line's start (`--player-slot`; its model in that slot's place, `ScreamerScene::PutModelAt`); the HUD shows POSITION 10 on the grid (level cars ordered by slot). The remaster's own races keep the pole and their chosen opponent count. |
| R3 | **Start lights.** The light sprite goes off, then one red, then two red at 2 s steps. Green at 6 s starts the race, and the lights go at 8 s. | `GFX/GAME.DAT` GAMEH.SPR 0-3 | **PRESENT** for Screamer 1's NORMAL GAME (increment 5a), as measured on the original under DOSBox: the race's clock starts 6 s before GO with the race's fade-in (`--countdown 6`, passed by CAR SELECTION); GAMEH.SPR/0 (off), /1, /2 at 2 s steps, /3 green at GO, gone 2 s later, at (240, 108); the sprites from the front-end pack (recipes Real-ESRGAN v9 / CPU v10, `race_screen`) through `S1FrontView`, or the developer HUD art (`src/Overlay.cpp`) when present; the remaster's countdown digits and GO! are left out. The remaster's own races keep their 3 s countdown. The voice's THREE / TWO / ONE at the lights: increment 9. |
| R4 | **Revving on the grid.** Before the green light the pedal revs the engine without moving the car, and an automatic held high launches with wheelspin. | CARS.DTR | **PRESENT** (classic model: `src/Race.cpp:980-987`). |
| R5 | **Race screen labels and numbers:** LAP n/N, POSITION, TOTAL, LAP TIME, BEST LAP, with times as mm:ss:hh. | `GFX/GAME.DAT` IMPLET_H.PKC, GAMEH.FNT | **PRESENT** (increment 5b; before it the installed product drew the remaster's fallback HUD: its art `GAME_hud.*` came only from the developer tool). The local generation's stage `tools/hud_assets.py` (recipes Real-ESRGAN v10 / CPU v11) writes `GAME_hud.png` / `.bin` / `.json` next to the track: the IMPLET_H labels and the radar sprites through the recipe's network, the GAMEH.FNT digits in their race ramps by scale4x; the installer validates them and the installed index lists them (`hud`). Every text was matched exactly on the original's frames at the overlay's places (`src/Overlay.cpp`); corner groups anchored to the screen edges (decision 2). The S1 races from the pages show the original's clocks (TOTAL and LAP TIME from the first crossing of the line, LAP and POSITION stopped at the race's end: `S1RaceClocks`, `src/S1Records.*`). The shared HUD setting keeps its slight 3D by default (`flat` the exact original look). |
| R6 | **BEST LAP clock = the record to beat.** It shows the track's lap record (default 03:00:00, as in DOSBox `end.png`). A faster lap replaces it during the race, and the commentator says "new lap record". After PLAY AGAIN it shows the last race's best. | CHOICE.DAT records | **PRESENT** for Screamer 1's NORMAL GAME (increment 5b), as measured on the original under DOSBox: the race from CAR SELECTION starts the clock at the track's lap record in Screamer 1's profile (`--s1-best-lap`; fresh 03:00:00); every faster lap takes it at once; after PLAY AGAIN?'s YES the next race starts at the last race's best lap when it was finished (measured: 00:37:48 after a race whose best was slower than the 00:34:48 record), else at the clock as it stood. The remaster's own races keep their race's best lap. The voice's "new lap record": increment 9. |
| R7 | **Checkpoint clock and TIME OVER.** The countdown starts at 15 s at the green light. At the line and at every checkpoint marker it becomes what is left / 5 + the track's bonus time. At zero the engine stops pulling, and the race ends when the car has stopped. | `DATA/MAPn.DAT` MAPn.MRK (checkpoint flags), MAPnA-E.DTR bonus | **PRESENT** for content with classic driving data (MAP1): `src/Race.cpp`, `src/Overlay.cpp`; drawn in the installed product since increment 5b (the generated HUD art). The bonus is the difficulty file's (P3; NORMAL by default). Tracks without classic data show an approximation (`src/Overlay.cpp`). |
| R8 | **Outside-view instruments.** Rev counter with an eased needle, plus km/h and gear windows. | `GFX/GAME.DAT` IMPRES_H.PKC, GAMEH.FNT | **PRESENT** (`src/Overlay.cpp`; in the installed product since increment 5b: the generated HUD art). Measured (increment 5b): in the S1 race they go when the end camera arrives at its post (it jumps there from 3.5-4.3 units left: `s1end::kArrive`), the rest of the HUD stays. |
| R9 | **Radar.** A darkened window in the bottom left with the track's walls, opponent dots and the player arrow, turned nose-up. The M key steps the zoom through three levels and off (default the closest; saved). | `GFX/MAPnH.DAT` MAPn.MMP walls, GAMEH.SPR 4-5 | **PRESENT-DIFFERENT.** It is drawn after the original, at one fixed zoom (`src/Overlay.cpp`), with the track's MMP walls and GAMEH.SPR 4-5 from the generated HUD art since increment 5b. M is the remaster's music mute (`src/main.cpp`). |
| R10 | **Views:** bumper camera, cockpit (2D dashboard picture with needles and a gear lamp), near chase (the starting view) and far chase. A change of view is a short fly-across, not a cut. There is no reset key in the original. | `GFX/GAME.DAT` COCKnnA/BH.PKC, GAMEH.SPR gear lamps; CARS.DTR COCKnnH | **PRESENT-DIFFERENT.** Classic near and far chase (`src/ClassicCamera.h:27-32`), a 3D interior cockpit (owner decision: modern vehicle geometry), trackside and orbit cameras, C cycles them (`src/main.cpp:1401`). There is no bumper view. R / Backspace reset is a remaster addition. |
| R11 | **Opponents.** Each follows its own racing line at the difficulty file's top speed times the pace of the lap marker it is on. There is one overtaking rule and a catch-up, they never knock props, and above PRO they are all Bullets. | MAPnOPP.SPL, MAPn.MRK, MAPnA-E.DTR | **PRESENT-DIFFERENT.** A kinematic racing-line AI with grip and weather rules of its own (`src/ScreamerScene.h:59-62, 130-141`). |
| R12 | **Props.** Cones, barrels and similar objects laid out per mode can be knocked flying, and a hit costs speed. Two cheats switch to other prop sets. | MAPnOST.SPL (normal), MAPnCNG.SPL, MAPnSLA.SPL; MAPnDAT.DTR OSTACLES; AZCONO/AZSTAC/AZTNT.3DX | **PRESENT-DIFFERENT, to verify.** Props exist as track collision objects, and the classic car ignores them. Since S1-008 c7 (2026-12-03) a reusable knock-over mechanism (`src/KnockProps.*`) handles the generated street lamps inside the original drivable area. The original's per-mode prop sets and their cheats are not wired yet (S1-070). |
| R13 | **Race sound effects.** The engine note follows the revs, with its own sample in tunnels and for the Bullet. There are sounds for skids, wall hits, crashes, prop hits and car contact. Opponents' engines have Doppler and pan, and the scenery has positional sounds (plane, helicopter, train, tram, sea, waterfall, fairground, crowd and others). | `DATA/SOUND.DAT` (92 samples, 8-bit 11025 Hz), `DATA/GEN.DAT` SFXSBASE.DTR, MAPnDAT.DTR SOUND_FX | **MISSING** ("SOUND EFFECTS: LATER", `src/Frontend.cpp:803`). |
| R14 | **Commentary.** THREE / TWO / ONE / GO at the lights, then voice lines for checkpoint, lap, last lap, new lap record, crash, skid, hitting a car, wrong way, stopped, bends, taking the lead, losing it, hurry, lapping, last place, win, lose, time over, cones / all done. Each line has up to three recordings and is queued with delays. It is switched by the SPEECH option. | `DATA/SOUND.DAT` voice samples, `DATA/GEN.DAT` SPFXBASE.DTR / SPFXFULL.DTR, MAPn.MRK bend flags | **MISSING.** |
| R15 | **Race music.** Each track's own CD audio song, looped for the whole race (tracks 1-6 play CD tracks 06, 04, 05, 07, 08, 02). | CD tracks 02-08; `DATA/GEN.DAT` MENU.DTR CD_TRACKS | **PRESENT.** Played straight from the user's CD image (`src/Music.h:1-60`, `src/Music.cpp:31-33`), started with the countdown (`src/main.cpp:1484-1495`). |
| R16 | **P = CD player screen.** The race stops under a darkened picture of a car stereo. Seven buttons: play, eject, previous, next, volume down, volume up, and which volume (CD / FX / MU). The disc's track numbers are shown with the chosen one blinking, and the volumes are drawn as bars. Play or ESC leaves and plays the chosen track. The volumes are saved. | `GFX/GAME.DAT` CDFRONTH.PKC, GAMEH.SPR (buttons), GAMEH.FNT | **MISSING.** P is the remaster's pause (`src/main.cpp` key help: "the music pauses with P"). |
| R17 | **ESC in a race = PLAY AGAIN?** (YES / NO). The original has no pause menu. | GAME.TXT 19-21 | **PRESENT** for Screamer 1's NORMAL GAME (increment 5a): ESC stops the race at once and opens the original's PLAY AGAIN? (E4; `Frontend::OpenS1PlayAgain`); there is no pause menu in it. The remaster's own races keep their pause menu (RESUME, RESTART, CAMERA, OPTIONS, QUIT TO MENU, QUIT GAME). |

### 2.7 End of race, replay, PLAY AGAIN, records entry

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| E1 | **End screen.** On finishing, the engine sound stops and a voice plays ("win", "lose" or "no time"). Centred in the big font it shows GREAT! (only if first), "<1ST..10TH> POSITION" and the total time, or TIME OVER. It stays 5 s and until the voice ends, and ENTER cannot skip it. Special modes show YOU MADE IT! / PERFECT! or TRY AGAIN instead. | GAME.TXT 0-15, 22; GAMEH.FNT; voice samples | **PRESENT-DIFFERENT** (increment 5a) for NORMAL GAME, as measured on the original under DOSBox: from the frame the race is over (finished, or out of time with the car stopped) the user's GAME.TXT lines in GAMEH.FNT/0 through ramp 2 of the race palette, centred as the original (x = 2 floor((320 - w / 2) / 2)): TIME OVER at y 180, or "<ordinal> POSITION" at 180 and the total time at 240 (every ink pixel matched the original's), over the race and its HUD; the race runs on; after 5.02 s PLAY AGAIN? (E4); ENTER does nothing (`src/S1RaceEnd.*`, `S1FrontView::BuildEndScreen`). Different: no voice and no engine sound to stop (increment 9: the hold is exactly 5.02 s); GREAT! (first place, not reached under DOSBox) one line pitch above at y 120 (inferred). TIME ATTACK (increment 7a, measured): YOU MADE IT! (GAME.TXT 14) alone at the same line (y 180, every ink pixel exact), TRY AGAIN after a slower run (inferred at the same line), TIME OVER out of time; PERFECT! with increment 7b. The time is the original's total since increment 5b: from the first crossing of the line to the finish, the HUD's TOTAL (`S1RaceClocks`). The original shows GAME.TXT 14 alone after a non-perfect G4 or G5 finish and 22 alone after expiry, followed directly by E4. See the [special mode observations](plans/20261217_131930_special_mode_observations.md). |
| E2 | **End camera.** At the finish the view switches to the trackside cameras: the post nearest the car, looking at it from no more than 1500 units away. | MAPnRPL.SPL | **PRESENT** (increment 5a), as measured on the original under DOSBox (its rendered camera and the player's record, a race out of time and a finished one): from the frame after the race is over, the replay post (the user's MAP1RPL.SPL, `MAP1_cameras.json`) nearest the car in plan, on the line from the car's road point to the post 1500 units from the car (on the post when nearer), looking at the car with the race lens; it flies across from the race's camera (0.95 per 1/50 s, the attract cameras' law: no cut, as measured) and follows the car as it rolls to a stop (`S1EndCamera`, `src/S1Attract.*`). A later change of post is a cut that restarts the DLSS/TAA history and the motion blur (inferred: not seen on the original). |
| E3 | **Replay.** After a finished normal race the game shows the whole race again, re-run from the recorded controls. It uses trackside cameras with cuts and no instruments, clocks or radar, and an "R" blinks in the bottom left. It can be skipped. It is saved as a temporary replay that a record can keep (K3). | `REPLAYS/` folder; MAPnRPL.SPL; GAMEH.FNT | **PRESENT** (increment 6), as measured on the original under DOSBox (the replays of five finished races, two of them watched to their end, and a kept one; guest memory, frames, DAC, its own audio): the S1 race records every frame it draws (`src/S1Replay.*`, `src/ScreamerReplay.cpp`: every car's chassis, body on its springs, wheels, lamps, the contacts and the knock-over props; the remaster's own format, not the original's controls: the evidence is in the plan); at the end screen's end a finished race stops, fades out over 0.5 s, and the whole race is shown again from its first frame, fading in over 0.5 s with the race's song from its start: the player's car alone from the replay post nearest it (the end camera's placement, 1500 units), every post change a cut that restarts the DLSS/TAA history and the motion blur (`S1ReplayCamera`); no instruments, clocks or radar; the start lights on its clock; from the race's end the end screen's lines; the R of GAMEH.FNT/0 through ramp 6 at (16, 340), lit 1.28 s and off 1.28 s, anchored bottom left (`S1FrontView::BuildReplayMark`). ENTER does nothing; ESC and its last frame open PLAY AGAIN? (0.33 s later). No replay after a race out of time or left. Every recorded frame drawn bit for bit as the race drew it (headless check). Different: the R's phase starts lit (the original's runs on a clock of its own); the engines heard from the camera wait for the race sounds (R13). |
| E4 | **PLAY AGAIN?** The picture is darkened three times, with PLAY AGAIN? / YES / NO and the chosen word blinking. YES sets up the same race again without a loading screen. NO returns to the menu. It is asked after every mode except a won championship race, and the special modes get it without a replay. | GAME.TXT 19-21 | **PRESENT-DIFFERENT** (increment 5a) for NORMAL GAME, as measured on the original under DOSBox: the race stops (ESC, or the end screen's end); 0.33 s later its 3D picture alone (no HUD, no end texts) darkened by 0.75 three times (a display-space multiply: 0.42 measured over 42 000 pixels), PLAY AGAIN? at y 104 and YES / NO at 184 / 244 in GAMEH.FNT/0, the question and the chosen answer through ramp 2, the other through ramp 14, the chosen one dim / lit every 0.16 s from the question's first frame; YES chosen; UP / DOWN choose, ENTER leaves with the choice, ESC with NO, all silent; a 0.5 s fade of picture and music; YES: the same race again without LOADING (`--s1-race-again`: black, then its 0.5 s fade-in and lights), NO / ESC: the S1 main page (MENU1) (`S1PlayAgain`, `ScreenId::S1PlayAgain`, `S1FrontView::BuildPlayAgain`). Different: YES loads the race again in a new session (black meanwhile; the original restarts 0.05 s after its fade); after a finished race it comes after the replay (ESC in it, or its end: increment 6; the records: 5b); TIME ATTACK's runs get it without a replay (increment 7a, measured: after the end screen, or ESC; YES the same run again against the ghost now kept, NO the main page on SPECIAL MODES); the championship with increment 8. The remaster's results screen, RESTART and pause menu are not used by these races. |
| E5 | **Records entry.** After a normal or championship race that was finished (not timed out, not left), the best lap always goes into the track's lap table, and the total only in a 3-lap race, each with the 3-letter name. | CHOICE.DAT | **PRESENT-DIFFERENT** (increment 5b) for NORMAL GAME, as measured on the original under DOSBox (its record tables in guest memory): when PLAY AGAIN? is answered (YES, NO or ESC; not at the finish) a finished race enters Screamer 1's profile (`S1EnterResult`, `Frontend::EnterS1Result`): its best lap always, its total in a 3-lap race, under the profile's name, above the first row it is not slower than; out of time or left with ESC: nothing. The total keeps its replay (the "R", increment 6). Different: the championship's with increment 8. The remaster's own races keep `records.json`. |

### 2.8 Game modes

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| G1 | **NORMAL GAME:** name, track, car, loading, then a race with the options' laps and difficulty against nine opponents, the end screen, records, replay, PLAY AGAIN?, and back to the menu. | as above | **PRESENT-DIFFERENT.** The original's ENTER YOUR NAME, TRACK SELECTION, CAR SELECTION and LOADING (increments 4a-4b), then the classic race with LAP NUMBER's laps, DIFF.'s file, DETAIL and MUSIC against nine opponents, the player behind them; the original's start lights, end screen, end camera and PLAY AGAIN? (ESC in the race too), YES the same race again without LOADING, NO back to the S1 main page (MENU1) (increment 5a); the original's race HUD and clocks, BEST LAP as the record to beat and the records entered at PLAY AGAIN?'s answer (increment 5b); the replay after a finished race and the totals' kept replays (increment 6). Elsewhere QUICK RACE: track, car, laps 1-20, opponents, time of day and weather, then the race and results (`src/Frontend.cpp`). |
| G2 | **CHAMPIONSHIP.** NEW goes name, car, then stage 0; RESUME returns to the text screen before the race that was lost. There are four leagues (ROOKIE, AMATEUR, PRO, BULLET) of six races each: tracks 1-6 in order, 3 laps, opponents from data file A / B / C / E (the Bullet league is all Bullets). Each race is preceded by a picture screen (WELCOME TO <league> / PREPARE FOR THE NEXT RACE!) and followed by the standings (POS / TRACK / TIME / SCORE, QUALIFY, TOTAL SCORE). Points are 9 / 7 / 5 for the first three places. To go on, the player must finish in the first three (the Bullet league: win) and not run out of time, and the league fails as soon as its target can no longer be reached. After race 6 the total must reach 42 / 46 / 50 / 54. A won league gives CONGRATULATIONS! NOW CHALLENGE <next> and opens new tracks. Winning everything gives "YOU'RE THE GREATEST DRIVER EVER! NOW THE BULLET IS YOURS!", which unlocks the Bullet, the reversed tracks and AFTERBURNER. Losing gives LOSER!! BETTER LUCK NEXT TIME!. A race left with ESC records nothing. | `DATA/LOCAL.DAT` CHAMP.TXT; `GFX/GRAF.DAT` CHAMP0-7H.PCX (league pictures, the LOSER crash, the standings, the Bullet, the champion); MENUH.FNT; CHOICE.DAT state | **MISSING** (named as a disabled "later" line: `src/Frontend.cpp:617-620`). |
| G3 | **TIME ATTACK** (NEW / RESUME). One lap, alone, with the normal countdown. The run is recorded, and if it beats the stored one it is saved as the track's ghost file and the run restarts with the ghost. The two recordings alternate between the last two grid places. The ghost does not collide. End: YOU MADE IT! / TRY AGAIN. RESUME without a file runs without a ghost. | `REPLAYS/MAPn.ATK` (written by the game) | **PRESENT-DIFFERENT** (increment 7a), as measured on the original under DOSBox (one session: NEW, a finished run, YES, RESUME with and without a file, ESC; guest memory, frames, DAC, its own audio, the REPLAYS folder listed only): the name, track and car screens, LOADING, then the classic race of one lap, alone, the normal start lights; without a ghost from the 9th grid place with the BEST LAP clock at 0 (no lap takes it); with one, the kept run drawn from its own place on the run's clock and the run from the other of the last two places, the clock at its time, POSITION 2 while it leads; finished: YOU MADE IT! (or TRY AGAIN when slower) at the end screen's line for 5.02 s with the end camera, then a run that beat the ghost (or ran without one) is kept as the track's ghost, PLAY AGAIN? without a replay (YES: the same run against the ghost now kept; NO: the main page on SPECIAL MODES); out of time TIME OVER; no record entered (`src/S1Attack.*`, `S1AttackFlow`, `src/Frontend.*`). The ghost is the remaster's own recording of what the run drew (`s1_ghost_t<n>.s1gh` next to Screamer 1's profile; the original's files are never read), drawn with the scene's ghost draws: nothing simulates it and nothing collides with it (checked to the bit). Different: the ghost's look is the remaster's translucent ghost and its car the car it was recorded with (neither seen on the original: open, see the plan); TRY AGAIN's place is inferred (YOU MADE IT!'s). Elsewhere TIME TRIAL: laps 1-20, a ghost of the best single lap per track and car (`src/Ghost.*`), in Screamer World. |
| G4 | **CONE CARNAGE.** Alone for one lap. On the first track the starting view matches solo G3. The starting line and the finish refill the clock. Each observed new cone knockdown adds 1 s. | MAPnCNG.SPL, MAPnA-E.DTR (carnage value), AZCONO.3DX, voice samples | **MISSING.** The [special mode observations](plans/20261217_131930_special_mode_observations.md) cover the clock, contacts, results and visible persistence. Scoring a previously struck cone and the all-cones result remain unconfirmed. |
| G5 | **SLALOM.** Alone for one lap, starting like G4. A scored gate plays a sound and increases the clock. Most observed increases are 2 s. A post can fly away during a scored passage. Contact by itself is insufficient. | MAPnSLA.SPL, MAPnSLA.MRK (gates), DOOR.RAW | **MISSING.** The [special mode observations](plans/20261217_131930_special_mode_observations.md) cover the gate and checkpoint readings, including a 3 s increase. Repeat passages, a 4 s award and the criteria for a perfect result remain unconfirmed. |
| G6 | **NETWORK GAME** (several players over a network, or two over a serial link; NET GAME / SERIAL GAME, PLAYERS LIST, CHOOSING TRACK, FINAL RESULTS). | NETH.PCX, MENU.TXT 23-24, 48-52 | **MISSING. Frozen**, inventory only. |

### 2.9 Records, unlocks, cheats, audio, exit

| ID | Original behaviour | Original assets | Status in the remaster |
|---|---|---|---|
| K1 | **Record tables.** Per track, five best laps and five best 3-lap totals, each with a 3-letter name. The defaults are 3:00.00 and 15:00.00 under the name GRA. A total that kept its replay is marked "R". | CHOICE.DAT | **PRESENT** (increments 5b, 6). Screamer 1's profile keeps the six tracks' tables (`src/S1Records.*`, `src/S1Profile.*`; a fresh profile's: 5 x 03.00.00 and 5 x 15.00.00 under GRA, measured on a fresh copy; only tables that differ are written, so an older profile stays as it was). A total that keeps its replay is marked R (increment 6: the row's replay number, its file in the profile's folder). |
| K2 | **VIEW RECORDS** (OPTIONS). The list of the six tracks, then that track's screen: its loading picture with a darkened box, the track name, BEST TOTAL TIME and BEST LAP TIME with five rows each. UP and DOWN choose a total, and ENTER on one marked "R" plays its replay. | LOAD1-6H.PCX, MENUH.FNT, SCORE.TXT, MENU.TXT 22, 43-44 | **PRESENT** (increments 5b, 6), as measured on the original under DOSBox (frames, DAC, camera; 3b's sounds): the letter-cube page of the six tracks (MENU.TXT's, all six; MENU1), of which the installed ones only since increment 7a (owner decision 9: the others' tables stay in the profile, not listed); ENTER leaves the pages (pull-back, 0.5 s fade-out, MENU4) for the track's screen fading in over 0.5 s: its LOADnH picture (the menu scene's backdrop), the box (96, 72)-(548, 392) darkened twice by 0.75 in display space (measured x 0.553), the name in MENUH.FNT/3, the headings in /0, the rows in /1 fixed pitch at the measured places, the chosen total lit; UP / DOWN (MENU5, no wrap), ESC: black at once, the list fades in from outside (MENU1) (`ScreenId::S1RecordsList`, `S1Records`, `S1FrontView::BuildRecords`). ENTER on a total marked R plays its replay (increment 6, measured): the track's LOADING at once, the replay session (`--s1-replay`), ESC or its end: it stops, 0.33 s later a 0.5 s fade-out, then the records screen fades in again on that row with the menu song. A replay whose file is of another version or damaged is refused and its row loses the R; one whose track or car changed keeps the R and shows the reason on selection ([recording checks](INSTALLATION.md#recordings-after-regeneration)); the rows of a track that is not installed are not reachable (the track is not listed). |
| K3 | **Saved replays.** The replay of a race whose total entered the table is kept as a numbered file and linked to that row. | `REPLAYS/REPLAY<track><n>.RPL` | **PRESENT** (increment 6). When PLAY AGAIN? is answered and a race's total enters a track's table, the race's replay (written by the race next to the S1 profile) is kept as a numbered file in the profile's folder (`s1_replay_t<track>_<n>.s1rp`, the first number free) and linked to the row; a row that leaves the table takes its file with it (`s1kept::Keep`, `Frontend::EnterS1Result`). The remaster's own file (`TSES1RPL` version 1: header, packed states, CRC-32; about 2.3 MB per minute of race for ten cars); the original's files are never read. A 5b profile (no replay numbers) loads unchanged. |
| U1 | **Track unlock level.** A new game offers three tracks. Each won league opens the next one (up to six), with NEW TRACK AVAILABLE blinking. | CHOICE.DAT, MENU.TXT 53 | **PRESENT-DIFFERENT** (increment 4a). Screamer 1's profile keeps the unlock level (a fresh one three tracks, as a fresh copy of the original) and TRACK SELECTION offers those tracks only (the installed ones of them: owner decision 9). `S1Profile::AwardLeague` opens the next track and persists the final reverse unlock. The championship caller and NEW TRACK AVAILABLE remain for #30 and #31. |
| U2 | **The Bullet** (car 13), unlocked by winning the whole championship. | AUTO06.3DX, CARDAT.TXT, COCK06 | **MISSING.** |
| U3 | **Reversed tracks 7-12.** Tracks 1-6 driven the other way with their own data (racing lines, grid, markers, props, gates) and the names spelt backwards. They are offered after the whole championship. The pictures, song and walls are the forward track's. | `DATA/MAP1I-6I.DAT`, TRACKDAT.TXT | **PRESENT-DIFFERENT.** The [installed original layouts](plans/20261217_004033_reverse_layouts.md) use the paired art and their own MAPnI racing lines and markers. Selection uses the user's twelve names. The saved final league award unlocks the reverse row. Actual championship play is pending #30 and normal knock-over objects are pending #28. The separate World variants are unchanged. |
| U4 | **AFTERBURNER difficulty** (data file E), unlocked by winning everything. | MAPnE.DTR | **MISSING.** |
| C1 | **Cheats.** Words typed on any menu page, five letters each, are checked as they are typed, and a match plays a menu sound. TAZOR: the Bullet. VTELO: the six tracks. INVER: the reversed tracks too. ABURN: AFTERBURNER. MONTY / JOINT: other prop sets. CLOCK: the countdown stops. MIRRO: the picture and steering flipped left to right. UPDOW: the picture flipped upside down, with no cockpit view. The unlocks are saved, but the prop, clock and flip cheats last only until the game is left. | `DATA/GEN.DAT` MENU.DTR CHEATS; MENU9.RAW | **MISSING.** |
| A1 | **Volumes.** Three master volumes (CD audio, effects and speech, FM music), set on the CD player screen and saved. They start at about three quarters. | CHOICE.DAT | **PRESENT-DIFFERENT.** Music volume only (`src/Frontend.cpp:800-802`; + / - in the race). |
| A2 | **Music without the CD.** The original's music lines refer to CD audio. Without the disc's audio the game plays the same song order as FM synthesis (HMI MIDI files with AdLib instrument banks). | `DATA/MUSIC.DAT` MUSIC1-7.HMP, MELODIC.BNK, DRUM.BNK; HMIMDRV.386 (driver) | **MISSING.** The remaster offers the CD image, "new songs" or silence (`src/Music.h:17-31`). |
| X1 | **Leaving the game.** From the menu, back to DOS. There are no end credits: the credits live in the attract loop, and the championship's last picture screens are the ending. | none | **PRESENT-DIFFERENT.** QUIT on the title screen and in the pause menu (`src/Frontend.cpp:607, 863`). Leaving S1 should return to the selector. |

### 2.10 Count

| Area | PRESENT | PRESENT-DIFFERENT | MISSING |
|---|---|---|---|
| Boot (B1-B5) | 1 | 4 | 0 |
| Intro / attract (I1-I7) | 4 | 3 | 0 |
| Menu scene (M1-M6) | 6 | 0 | 0 |
| Pages (P1-P9) | 4 | 5 | 0 |
| Selection and loading (S1-S6) | 2 | 3 | 1 |
| Race (R1-R17) | 10 | 4 | 3 |
| End of race (E1-E5) | 2 | 3 | 0 |
| Modes (G1-G6) | 0 | 2 | 4 |
| Records, unlocks, cheats, audio, exit (K1-K3, U1-U4, C1, A1-A2, X1) | 3 | 4 | 4 |
| **Total (72)** | **32** | **28** | **12** |

**Remaster additions with no original counterpart.** They are kept in the shared Settings or as
optional extras, not in the S1 original menus: time of day, weather and day cycle; the quality
presets and DLSS; the orbit and trackside free cameras; the reset key; car and environment damage;
the slight-3D HUD; the "new songs"; the generated mirror tracks.

---

## 3. GPU/engine mapping

The owner's rule (scope, above) means every original screen is rebuilt from its parts on the
engine's existing passes. Nothing is emulated as a framebuffer. The engine has three stages:

1. **Scene pass.** D3D12 with ray-traced shadows and reflections, upscaled by DLSS/DLAA.
2. **Post stage.** After DLSS, at display resolution: motion blur, bloom, vignette and the like
   (`src/PostFx.h:5-10`).
3. **Overlay pass.** Sharp HUD and menu triangles at display resolution from one atlas
   (`src/Renderer.h:34-36`, `src/MenuView.h:3-8`). The original race HUD is already drawn this way
   (`src/Overlay.cpp:431-887`).

### 3.1 Common rules

- **Which pass.** What the original draws as 3D objects goes in the scene pass. Fonts, sprites,
  `.PKC` panels and darkened boxes go in the overlay pass, drawn from HD atlases at their original
  coordinates. The original's full-screen still pictures (`.PCX`) are 2D art. They become either a
  background layer behind a 3D scene (the menu screens) or a full-screen overlay picture (loading,
  championship, records).
- **Fill the whole screen (owner decision 2, 2026-12-03). No pillarbox bars.** The original
  coordinates (640x400 for the H set) are scaled by the display height, and every 2D element is
  anchored so the screen is filled as the original intended:
  - Centred items (titles, menu words, end texts, credits, logos, dialogs) are centred on the
    screen.
  - Corner groups anchor to the screen edges, as the HUD already does (`src/Overlay.cpp:466-489`).
  - Elements that span the full width (the SCREAMER logo bands with their horizontal speed lines,
    MENUH.SPR 14 and LOGOH.SPR 2; full-screen darkening and fades) extend to the real screen
    width. The speed lines continue to the edges and the darkening covers everything.
  - Movements that start off-screen (logos from the left, credit lines from the right) start from
    the real screen edge, so nothing pops in mid-screen.
- **3D scenes full screen at the native aspect ratio.** The attract race, the letter-cube menu scene
  and the model views keep the original lens and eye line for the vertical extent (Hor+). A wider
  screen shows more at the sides, and the centre matches the original composition. The race views
  put the eye line 65 % of the way down; the menu scene centres it. Where the original's row of
  models or cubes (cars, track maquettes, the name ring) would leave the sides empty, the
  neighbouring models simply show, as they stand in the scene anyway.
- **Full-screen pictures fill the screen.** The menu backgrounds, loading pictures and championship
  pictures keep their proportions at the display height and are filled out to the full width with an
  extension of the picture's own edges. The extension is blurred and darkened to match the original's
  dim backgrounds, and made deterministically during local generation (no generative outpainting:
  nothing that is not in the user's art). Cropping the picture to cover the screen was rejected
  because it would cut the top and bottom of the original composition. In the menu screens the 3D
  scene draws over the whole width.
- **Palette fades.** The original fades its palette to and from black. Here they become a linear
  colour fade of the final image in the post stage, after tone mapping. It is applied in display
  space and includes the overlay, so a fade looks the same as the original's, whatever the scene's
  exposure. Speeds and lengths come from the original (0.5 s race fades, 1 s intro skip, the menu
  fade rates).
- **Darkening through palette tables.** The original darkens through a palette lookup table (the
  radar window to 75 %, PLAY AGAIN? three times, the CD player and record boxes twice). Here it is
  a multiply of the display-space colour, by the same factor per application. The radar already
  works this way (`src/Overlay.cpp:835`). The other factors must be measured from the original's
  tables and written into the specification.
- **Text colours from palette ramps.** The original's glyphs hold 15 shades and are drawn through a
  16-colour ramp of the palette. Here they become a grey-shade glyph atlas plus a ramp lookup in the
  overlay shader. The ramps come from the screen's palette (MENU.COL, the picture palettes, the track
  palette), extracted at generation time. That avoids one atlas per colour. The HUD today bakes its
  four colour ramps into the atlas instead; either works, but the menus use many more colour
  combinations.
- **Blinking and colour switches.** The blinking choice of PLAY AGAIN?, NEW TRACK AVAILABLE, NETWORK
  NOT FOUND, the replay's "R" and the CD track number become overlay colour switches on the
  original's blink timing. **No palette cycling was found** in the S1 menus, HUD or intro (track
  animation is texture frames, which `tools/flipbook.py` already handles). This is to confirm against
  a DOSBox recording.
- **8-bit blend tables.** The track's 64x256 blend table drives see-through materials (smoke, glass,
  the cars' shadow) and brightening. Here these are alpha or multiply blends whose strength is
  measured from the table row a material uses. The race already does this for its own effects. In
  the menu, the car screen's shadow object becomes a real engine shadow, or a blended decal of the
  table's darkening strength if the shadow would not match the original's look.
- **Upscaling 2D art.** The H set (640x400) is upscaled x4 with Real-ESRGAN, as the HUD is. Alpha
  comes from palette index 0, with colour bleed so there are no halos at transparent edges (the HUD
  tool already bleeds them). Real-ESRGAN stays the default for the tiny fonts too; any per-asset
  change is an explicit, visible choice (no silent quality downgrade).
- **Lighting on unlit originals.** The original menu and track objects are unlit. The menu
  materials need a faithful setting: albedo plus a fixed key light, or emissive, so the letter
  cubes' bright front half and dim back half keep their contrast. Lighting must add depth, not change
  the colours. Effects that fit the menu scene: bloom on the bright letters, motion blur during
  fly-ins, turns and the camera pull-back, contact shadows between cubes. There is no weather or
  time of day in the menus.
- **Temporal upscaling.** Animated menu objects (turning cubes, sliding cameras) must write correct
  motion vectors. Every camera cut (attract post changes, replay and end cameras, a jump from loading
  to the race) must reset the DLSS history, or the picture smears.
- **Timing.** Every ease and blink runs on real time. Values the original defined per frame are
  converted to per second and checked against a DOSBox recording.

### 3.2 Per screen

| Screen (items) | Scene pass (3D) | Overlay pass (2D) | Engine effects | HD assets to generate | 4:3 / widescreen |
|---|---|---|---|---|---|
| Attract race (I1, I2, I5) | The track race scene as today, with no player car and the attract cameras (CAM.SPL posts) using the original lens | none | Everything the race has: RT, the track's default sky, bloom, motion blur. The 0.5 s fade in and the 1 s skip fade happen in the post stage. DLSS history resets at each post change. | Per-track content already made by the MAPn recipes, plus the camera-post splines (CAM.SPL, RPL.SPL) carried into the track content | Hor+ |
| Logos and credits (I3, I4) | none | The Virgin, Graffiti and SCREAMER logos and the credit lines sliding in and out | None on the art itself (it stays flat and sharp, as the original's). It sits over the attract race with its effects. | LOGOH.SPR x4 with alpha; ATTRH.FNT as a shade atlas with its ramp | Centred on the screen (the SCREAMER band extended to full width). The slides start from the real screen edges. |
| Menu pages (M1-M3, P1-P9) | **Done in increment 3a:** a "menu scene" kind (`src/S1MenuScene.*`, `--s1-menu`): the letter cubes as engine meshes at the measured places, rippling, turning, flying in (two styles) and pulled back, from the pure model `src/S1Menu.*`; the original's camera and lens with its tall pixels (`CameraState::pixelAspect`); the MENU1H picture and its extensions as a screen backdrop drawn by the sky pass (`IScene::Backdrop`), fixed to the screen with no motion | The SCREAMER logos sliding in from the real left edge; NETWORK NOT FOUND blinking (MENUH.FNT/0, ramp 2) | Unlit (the textures' own colours), no ray tracing, no vignette; bloom on the white letters (`--bloom-threshold 0.7`), motion blur from the cubes' motion vectors, a DLSS/TAA reset when a page appears; at most 60 frames per second (risk 15); contact shadows left out (they darkened the original colours) | Nothing new: increment 0's letter cube with its HD frames, MENU1H with its extension, MENUH.SPR 14-15, MENUH.FNT | Hor+ for the cubes; the picture as in 3.1 |
| Name ring (S1) | **Done in increment 4a:** the 26-cube ring with its drop-in bounces and the camera walking round it (`src/S1Select.*`), the chosen letter turning to it; a camera anywhere in the menu scene (`S1MenuFrame::freeCamera`) | ENTER YOUR NAME; the three letters at their measured places and the dash under the position (`S1FrontView::BuildSelect`) | As the menu pages; MENU2H with its extensions as the screen backdrop, uploaded again at the screen change (`Renderer::RefreshBackdrop`) | Nothing new (increment 0's letter cube and MENU2H) | as above |
| Track selection (S2) | **Done in increment 4a:** the unlocked tracks' maquettes (AMAPn, every part, flat-coloured faces) in a row, turning together; the camera sliding between them | Arrow sprites towards the other shown tracks (the side pressed lit); track name; NEW TRACK AVAILABLE: increment 8 | Unlit, the faces' own colours (the original's look, checked against DOSBox at the same turn); no lighting or shadows added yet; MENU3H as the screen backdrop | Nothing new (increment 0's AMAP1-6 and MENU3H) | as above |
| Car selection (S3, S4) | **Done in increment 4b:** the HD race cars of the track's content (`src/S1RaceCars.*`: body, glass, wheels and their HD materials, read on a worker thread while NORMAL GAME's first screens run, added to the menu scene at the car row's black first frame, `Renderer::ReloadScene`) in a row, turning together; the camera sliding; no ground shadow (the original has none) | The MENU4H background; name, transmission, MAX SPEED, GRIP and ACCELERATION bars (MENUH.SPR 4-13); arrows towards the other shown cars | The original's unlit look with the race's ray-traced shadows and clear-coat reflections on the cars (that screen only), bloom; 60 frames per second at about 30 W | Nothing new (the race content's cars and HD pack, MENU4H). **Owner decision 6** applied; second paint jobs: a later content recipe | as above |
| Screen changes (M2) | **Done in increment 3a:** the camera pull-back and roll when leaving the pages for a game screen (measured); between the pages the old cubes vanish and the new page flies in | none | A display-space fade to black (0.5 s) and in (1.6 s from outside the pages), overlay included; motion blur | none | n/a |
| Loading (S6) | none | **Done in increment 4b:** LOADnH full screen with LOADING (the menu session's last frame, then the race's first ones); it stays up until the race's frames are steady, fades out over 0.5 s, then the race fades in over 0.5 s | Display-space fades | Nothing new (increment 0's LOAD1-6H with their extensions, MENUH.FNT) | Picture extended to full width (3.1) |
| Race screen (R3, R5-R9) | the race | **Done in increment 5b:** the overlay (`src/Overlay.cpp`) with the generated art; the start lights from the front-end pack alone (one source, one drawing path) | As today. The radar darkening is already a multiply; the outside-view instruments go when the end camera arrives (measured) | Generated by the recipe stage `tools/hud_assets.py` (v10 / CPU v11: `GAME_hud.*` next to the track) | Anchored by role (decision 2); flat or the shared setting's slight 3D |
| End screen and end camera (E1, E2) | **Done in increment 5a:** the end camera on the RPL posts (`S1EndCamera`): the nearest post, 1500 units from the car, flying across from the race's camera (measured: no cut at the switch); a later post change a cut with a DLSS/TAA and motion-blur reset | GREAT!, the ordinal POSITION, the time, TIME OVER in GAMEH.FNT/0 through the race palette's ramp 2, centred as the original, over the HUD (`S1FrontView::BuildEndScreen`); YOU MADE IT!, PERFECT!: increment 7 | All race effects | GAMEH.FNT/0 and the start lights GAMEH.SPR/0-3 in the front-end pack (recipes Real-ESRGAN v9 / CPU v10, `race_screen`: the installed content had no race-screen art) | Centred |
| PLAY AGAIN? (E4) | **Done in increment 5a:** the race's 3D picture, stopped | PLAY AGAIN?, YES, NO with the blinking choice (ramps 2 and 14 of the race palette) | Darkening: three overlay quads of 25 % black over the whole screen after tone mapping (0.75 three times, a display-space multiply as the radar's); the way out's 0.5 s display fade | none new (the race-screen art above) | Centred; the darkening covers the full screen |
| Replay (E3) | **Done in increment 6:** the race's recording drawn again (`ScreamerScene::ShowReplay`: no simulation), the player's car filmed from the replay posts (`S1ReplayCamera`: the nearest post, 1500 units, cuts) | The start lights on the replay's clock, the end screen's lines from the race's end, the blinking R (GAMEH.FNT/0, ramp 6, bottom left); no instruments, clocks or radar | All race effects (the damage, the marks and the effects from the recorded contacts and cars); a DLSS/TAA and motion-blur reset at every cut; display-space fades (the race's 0.5 s out, the replay's 0.5 s in) | none new (the race-screen art of 5a) | as the race; the R anchored to the left screen edge |
| CD player (R16) | The frozen race picture | CDFRONTH panel, button sprites, track numbers, volume bars | Darkening multiply (two steps) | CDFRONTH.PKC upscaled; GAMEH.SPR buttons | Panel centred; the darkening covers the full screen |
| Championship and records screens (G2, K1-K2) | none (or the menu scene with no letters); **records done in increment 5b:** the menu scene with the track's LOADnH as its backdrop | **Records:** the darkened box, the name, the headings and the rows at their measured places (`S1FrontView::BuildRecords`); the championship's: increment 8 | Darkening multiply (two applications of 0.75, display space, under the texts); screen fades | Nothing new for the records (increment 0's LOADnH and MENUH.FNT); CHAMP0-7H.PCX with increment 8 | Picture extended to full width (3.1); tables centred |
| Picture cheats (C1: MIRRO, UPDOW) | The 3D picture is flipped left-right or upside down in the post stage, before the overlay (the original flips before drawing its instruments), and MIRRO also reverses the steering | The HUD stays unflipped | Post-stage flip | none | n/a |

### 3.3 Where the HD assets come from (local generation)

A new **front-end stage** of the local generation recipe (with new archive identities, receipts and
installer validation, like the MAP1 recipe) would:

1. Read `GFX/GRAF.DAT`, `GFX/MENU.DAT`, `DATA/LOCAL.DAT`, and `DATA/GEN.DAT` for MENU.DTR.
2. Write an HD **menu atlas**: logos, menu sprites, CD panel and button sprites, shade-glyph fonts
   (ATTRH, MENUH) and their ramp tables from MENU.COL and the picture palettes. Real-ESRGAN x4 of the
   H set, with alpha bleed.
3. Write the **HD pictures**: MENU1-4H, LOAD1-6H, CHAMP0-7H and NETH upscaled x4, each with its
   deterministic side extension.
4. Write a **menu 3D content file** with the menu objects (ALETTER, AMAP1-6, AAUTO00-06, ASHADOW) and
   their HD textures. The letter frames and MENU.MLB materials are upscaled.
5. Leave the `.TXT` texts and menu sounds to be read at run time (no generation).

Each **per-track recipe** (MAP1 now, MAP2-6 and the reversed MAP1I-6I later) adds the camera-post
splines (CAM.SPL, RPL.SPL), the mode layouts (CNG, SLA, OST, SLA.MRK) and the A-E data files to the
track content.

## 4. Dependencies and risks

### 4.1 New runtime asset extraction (local generation path)

The current recipe (`s1-map1-shadow-realesrgan-v5`) reads four archives: `DATA/MAP1.DAT`,
`GFX/MAP1H.DAT`, `GFX/GAME.DAT` and `DATA/GEN.DAT` ([LOCAL_GENERATION](LOCAL_GENERATION.md)). The full
game needs these additions, each with archive identities in a new recipe and validation by the
installer:

| Archive (user's copy) | Members needed | For | Treatment |
|---|---|---|---|
| `GFX/GRAF.DAT` | LOGOH.SPR, ATTRH.FNT, MENUH.FNT, MENUH.SPR, MENU1-4H.PCX, LOAD1-6H.PCX, CHAMP0-7H.PCX, NETH.PCX | intro, menus, loading, championship, records | 2D art upscaled locally (Real-ESRGAN x4, as the HUD) into the menu atlas and the HD pictures with side extensions. The fonts become shade atlases plus palette ramp tables (section 3.1). |
| `GFX/MENU.DAT` | ALETTER.3DX, AAUTO00-06.3DX, ASHADOW.3DX, AMAP1-6.3DX, MENU.MLB, MENU.COL | the 3D menu scene on the engine | A new export path for menu objects into a menu 3D content file with HD textures. They use the menu's own material table and palette, and the letter cube's texture holds one frame per character (76 frames). |
| `DATA/LOCAL.DAT` | ATTR, MENU, GAME, CHAMP, SCORE, TRACKDAT, CARDAT `.TXT` | every word on screen, the credits, car stats | Read at run time, never copied into source. |
| `DATA/SOUND.DAT` | MENU1-9.RAW; engine, effect and scenery samples; voice samples | menu sounds, race sound, commentary | 8-bit 11025 Hz PCM, resampled at run time. |
| `DATA/GEN.DAT` (already read) | MENU.DTR (menu sounds, cheats, CD order), SFXSBASE / SPFXBASE / SPFXFULL.DTR | sounds, commentary, cheats | Extend the existing GEN extraction. |
| `DATA/MAP2-6.DAT`, `GFX/MAP2-6H.DAT` | everything already used for MAP1, plus CAM.SPL, RPL.SPL, CNG/SLA/OST.SPL, SLA.MRK, A-E.DTR | the other five tracks, attract cameras, end and replay cameras, modes | Per-track content generation, as for MAP1. |
| `DATA/MAP1I-6I.DAT` | the reversed tracks' data | reversed tracks | New. |
| `DATA/MUSIC.DAT` | MUSIC1-7.HMP, MELODIC.BNK, DRUM.BNK | music without a CD image (A2) | Required (owner decision 3). Read at run time and played through the remaster's own FM path. |

The CD image (`game/Screamer/cd/Screamer.cue/.bin`, audio tracks 02-08) is already read at run time
by `src/Music.cpp`.

### 4.2 Risks

1. **Menu 3D scene formats.** The menu objects are the same object format as the track pieces, but
   they use their own material table, a 76-frame letter texture and the largest models in the game
   (the track previews). An exporter that silently drops blocks would break the previews, as happened
   in the reference port. Add a vertex and face count check per object.
2. **Palette-driven presentation.** The original fades, darkens and colours text through palette
   operations. On the GPU these become display-space fades and multiplies after tone mapping, plus
   ramp lookups in the overlay (section 3.1). Each must be specified per effect (fade rates, darken
   factors measured from the original's tables, blink colours). If any of them were applied in HDR
   scene light, fades and dark boxes would not match the original.
3. **Filling widescreen without bars** (owner decision 2). The menus, credits and end texts are 4:3
   compositions over 4:3 pictures. The section 3.1 rule (Hor+ 3D, every 2D element anchored by role,
   full-width bands extended, pictures extended from their own edges) needs checks on 16:9, 21:9 and
   16:10. Each slide path, the extension's seams, the full-width logo bands and the edge-anchored
   groups must be checked. On 21:9 a picture's extension is wider than the picture is. That is the
   case most likely to look wrong, and it needs the owner's visual acceptance.
4. **Attract determinism and the AI.** The attract sequence's look depends on the original opponent
   behaviour (R11) and the trackside posts (I2). With today's kinematic AI it will look like the
   original only roughly.
5. **Replays need a deterministic classic race.** The original replays by re-running the race from
   recorded controls. The remaster would have to record its own fixed-step inputs (AI included) and
   re-run them exactly. The original's `.RPL` / `.ATK` files are not a target: different physics
   step, and the files are the user's.
6. **Audio is the largest MISSING block** (R13, R14, M4, R16, A2). The project has treated audio as
   "the last phase" (`src/Frontend.cpp:803`). The flow can be delivered silent first, but the attract
   and the end screen (voice-timed) will feel incomplete until the voices exist. Increment 3b brought the first
   effects path: the menu sounds (M4) mixed on the music player's thread under the music, with a peak limiter; the race
   effects and the commentary (R13, R14) can join that mix.
7. **CD audio may be absent** on other users' copies. Owner decision 3 requires the original FM music
   then. That needs a player for the HMI MIDI files, the AdLib instrument banks and an OPL-chip
   emulation written to this project's own specification. A licence check is required before
   choosing any third-party chip emulator (the reference port uses Nuked OPL3, LGPL), and the
   reference port's player must not be ported.
8. **Content breadth.** The championship, unlocks, Bullet, reversed tracks and VIEW RECORDS (six
   tracks) all need tracks 2-6, MAPnI, all 13 cars and the manual gearbox in the *installed* content,
   with classic driving data per track and car. Today the installation has MAP1 and the Shadow only.
   These are separate content cards that S1-072's later increments depend on.
9. **Remaster versus original controls.** The original uses ESC = PLAY AGAIN?, P = CD player and
   M = radar zoom. The remaster uses ESC = pause menu, P = pause and M = music mute. Inside S1 the
   original bindings should win. The remaster's pause and options stay reachable from the shared
   Settings, or from a key the original does not use, if the owner wants them.
10. **Logos and names.** The Virgin and Graffiti logos and the credits names come only from the user's
    files at run time. No repository file, test fixture or screenshot may contain them (the DOSBox
    screenshots stay under `work/`).
11. **Look parity under lighting, tone mapping and bloom.** The original art is unlit and
    palette-exact. PBR lighting, the tone mapper and bloom can shift the menus' dark blue pictures and
    the letter cubes' bright and dim halves. This needs a faithful material setting for menu objects,
    the 2D layers composed after tone mapping, and side-by-side checks on a 4:3 crop against DOSBox
    captures for every screen.
12. **8-bit blend tables.** See-through materials, the menu car shadow and brightening come from a
    lookup table, not from alpha. Their HD equivalents are approximations whose strength must be
    measured per table row, or smoke, glass and shadows end up too light or too dark (the reference
    port's open note: the original's smoke looks darker).
13. **Sprite and font scaling.** Real-ESRGAN can halo transparent edges and smear the tiny clock
    digits. Fixed-pitch text depends on the original glyph widths. Non-integer display scales can make
    slide animations jitter unless positions are kept in original units and mapped once per frame.
14. **Temporal upscaling with animated UI-like 3D.** Turning cubes and sliding cameras without exact
    motion vectors ghost under DLSS. The attract and replay cameras cut often, and each cut needs a
    history reset. The 2D overlay must stay after DLSS so it stays sharp.
15. **GPU cost while idle.** The attract race and the menu scene with RT can run for hours unattended.
    They need a frame cap or a lighter preset in the menus. The project rule allows one GPU agent at a
    time, so overlay screens should first be checked headless with CPU previews
    (`MenuView::PreviewPng`); only the 3D screens need GPU runs.
16. **A new renderer path.** The menu scene is not a track: a background layer, a handful of animated
    meshes, its own camera, no sky and no weather. It needs either a "menu scene" kind in the renderer
    or a minimal synthetic track scene. This is the largest engineering piece of the front end.

---

## 5. Proposed delivery order (small runnable increments)

Each increment ends with the real `tse.exe` running it from the selector, a headless test where
possible, and a 15 s milestone video in `docs/videos` (project rule). Every screen runs on the GPU
path of section 3. The efforts are rough agent-days of focused work, excluding review, and they now
include the GPU adaptation.

Status 2026-12-03:
- Increment 0 is done (commit c9197bc; plan `docs/plans/20261203_131547_s1_front_inc0_assets.md`; video
  `docs/videos/20261203_170715_s1_front_inc0_assets.mp4`).
- Fonts use a sharp pixel-art enlargement (scale4x) instead of Real-ESRGAN, which rounded the glyphs.
- The CAM and RPL splines move to increment 2, which is the first to use them.
- Increment 1 is done (commit 813e636; plan `docs/plans/20261203_171833_s1_front_inc1_selector_intro.md`; video
  `docs/videos/20261203_185504_s1_front_inc1_selector_intro.mp4`).
  - Every intro position and timing was measured on DOSBox captures of the original; the logo and the first
    credit line land within 1 unit of the original in the 640x400 frame.
  - The attract camera is a chase view of the pack until increment 2.
  - The S1 main page is a flat placeholder until increment 3. Its first and third items open the remaster's
    quick race and time trial.
  - Without a CD image the intro plays the shared music setting. The original FM music arrives in increment 10.
- Increment 2 is done (plan `docs/plans/20261203_190423_s1_front_inc2_attract_cameras.md`; video
  `docs/videos/20261203_200418_s1_front_inc2_attract_cameras.mp4`).
  - Every attract-camera rule was measured on the original under DOSBox (guest memory of two attract races, MAP1 and MAP2);
    the CAM and RPL posts are in the MAP1 content (`MAP1_cameras.json`, recipes Real-ESRGAN v7 / CPU v8).
  - The main page's idle return (29.8 s + 0.5 s fade) and the attract rotation (Screamer 1's own profile) run; with MAP1
    alone every attract is on MAP1.
- Increment 3 is split in two. **3a is done** (plan `docs/plans/20261203_203025_s1_front_inc3a_menu_scene.md`; video
  `docs/videos/20261203_213933_s1_front_inc3a_menu_scene.mp4`).
  - The S1 menu pages are the original letter-cube scene on the engine (`--s1-menu`): MAIN, OPTIONS and the championship's
    NEW / RESUME page, measured on the original under DOSBox (guest memory of the menu's cube records and camera, its DAC):
    layout, lens, ripple, turns, the two fly-in styles, the fades, the pull-back and roll, the logos, NETWORK NOT FOUND.
  - The OPTIONS values (DETAIL, DIFFICULTY, LAP NUMBER, SPEECH, MUSIC) cycle with ENTER and are kept in Screamer 1's
    profile. No content change (increment 0's letter cube and picture).
- **Increment 3 is done.** 3b (plan `docs/plans/20261203_215011_s1_front_inc3b_sounds_options.md`; video
  `docs/videos/20261203_234020_s1_front_inc3b_sounds_options.mp4`):
  - The menu sounds (M4), measured on the original under DOSBox (its own recording of its mixer): the sample of every
    page action, at its own rate, centred, at the CD music's level; played under the menu song with a peak limiter. The
    later screens' actions (track or car left / right, name position, record row, cheat) are mapped and tested.
  - The OPTIONS on the S1 races started from the pages: LAP NUMBER (the quick race's laps), DIFF. (the difficulty file: the
    checkpoint clock's bonus, the AI's pace), DETAIL (LOW / MID draw to the original's measured 108.6 m, HI the full
    drawing), MUSIC (OFF silences the following S1 sessions, as measured: a song already playing goes on).
  - The cube punctuation: the network drew the dots of '.' and ':' as rings; recipes Real-ESRGAN v8 / CPU v9 draw the
    letter frames' isolated marks by an explicit scale4x method (MAP1 payload, camera posts and every other pack file
    unchanged).
  - VIEW RECORDS moves to increment 5 with the records (it does nothing yet, as NEW / RESUME until increment 8).
- **Increment 4 is split in two. 4a is done** (plan `docs/plans/20261204_002509_s1_front_inc4a_name_track.md`; video
  `docs/videos/20261204_012834_s1_front_inc4a_name_track.mp4`):
  - NORMAL GAME opens the original's ENTER YOUR NAME ring and TRACK SELECTION row in the menu scene, measured on the
    original under DOSBox (guest memory of the screens' objects and camera, its DAC, its own audio): the drop-in, the
    camera's walk, the chosen letter's turn, the shared alphabet, the row's maquettes, slide, arrows and names, every
    sound, the screen changes. Screamer 1's profile keeps the name (fresh GRA) and the unlock level (fresh three).
  - ENTER on an installed track leads, until 4b, to the remaster's quick race setup with the track fixed (the stand-in
    for the car screen), then the race with LAP NUMBER and DIFF.; a track that is not installed is refused (since 7a not shown:
    owner decision 9).
  - No content change (increment 0's letter cube, maquettes and pictures).
- **Increment 4 is done. 4b** (plan `docs/plans/20261204_013717_s1_front_inc4b_car_loading_race.md`; video
  `docs/videos/20261204_025332_s1_front_inc4b_car_loading_race.mp4`):
  - CAR SELECTION with the HD race cars of the track's content (owner decision 6) at the original's placement, framing,
    turning rate and stats, measured on the original under DOSBox (its car records and camera, frames, DAC and audio);
    ray-traced shadows and reflections on that screen; the cars that cannot be driven yet refused with a line (since 7a not
    shown: owner decision 9).
  - LOADING (the track's LOADnH, held until the race is ready, its 0.5 s fade-out) and the race's 0.5 s fade-in (R1);
    the classic NORMAL GAME race with the S1 OPTIONS, nine opponents and the player behind them (R2), back to the S1
    main page after it. The profile keeps the last car and track.
  - The manual gearbox is refused for now (not measured); the manual cars show their first paint job (the content's
    HD pack has no second ones). No content change.
- **Increment 5 is split in two. 5a is done** (plan `docs/plans/20261204_030633_s1_front_inc5a_lights_end_playagain.md`;
  video `docs/videos/20261204_040907_s1_front_inc5a_lights_end_playagain.mp4`):
  - The original's start lights (6 s from the race's start to GO), its end screen (TIME OVER, or GREAT! / the ordinal
    POSITION / the total time) for 5.02 s, its end camera on the RPL posts (the nearest post, 1500 units, a fly-across)
    and PLAY AGAIN? (ESC in the race or the end screen's end: the race stops, the darkened picture 0.33 s later, the
    blinking choice, YES the same race again without LOADING, NO / ESC the S1 main page, a 0.5 s fade of picture and
    music), all measured on the original under DOSBox (one session: a race out of time, PLAY AGAIN?'s keys, YES, a
    finished race driven by S1-066's follower, the replay's keys) and on 4b's session.
  - Content: recipes Real-ESRGAN v9 / CPU v10 add the race screen's big font and start lights to the front-end pack
    (`frontend_methods.race_screen`); every other generated file is unchanged.
  - Open after 5a (plan, "Open points"): GREAT!'s place is inferred (first place not reached under DOSBox); YES loads
    the race again (a short black, where the original restarts at once); the switch to the end camera is a fly-across
    as measured (no cut there); the remaster's HUD keeps its live POSITION and TOTAL under the end screen.
  - 5b follows: the record tables, BEST LAP as the record to beat, VIEW RECORDS.
- **Increment 5 is done. 5b** (plan `docs/plans/20261204_043930_s1_front_inc5b_hud_records.md`; video
  `docs/videos/20261204_060516_s1_front_inc5b_hud_records.mp4`):
  - The original race HUD through the local generation: recipes Real-ESRGAN v10 / CPU v11 add the stage `tools/hud_assets.py`
    (`GAME_hud.png` / `.bin` / `.json` next to the track: the labels, the rev counter, the HUD's fonts, the radar sprites and
    walls; every other generated file byte-identical to v9 / CPU v10's); the installer validates it, the installed index lists
    it. The start lights and the big font stay the front-end pack's (one source, one drawing path).
  - The race clocks as the original's (measured on 5a's session and two new DOSBox sessions: guest memory, frames, DAC): TOTAL
    and LAP TIME from the first crossing of the line (5.34 s after GO from the back of the grid on MAP1; the remaster 5.24 s),
    the laps at the line, TOTAL / LAP TIME / LAP / POSITION stopped at the race's end, the instruments gone when the end camera
    arrives; the end screen's time is that TOTAL. Races from the command line are unchanged (byte-identical traces).
  - The record tables in Screamer 1's profile (5 + 5 per track, names, fresh 03.00.00 / 15.00.00 under GRA), entered when
    PLAY AGAIN? is answered (finished races; totals of 3-lap races); BEST LAP as the record to beat (YES: the last finished
    race's best lap); VIEW RECORDS (the six tracks' page, each track's screen over its LOADnH picture).
  - Open after 5b (plan, "Open points"): the replay and its "R" (increment 6); the tie order of equal times (unmeasurable).
- **Increment 6 is done** (plan `docs/plans/20261204_062618_s1_front_inc6_replay.md`; video
  `docs/videos/20261204_080127_s1_front_inc6_replay.mp4`):
  - The replay after a finished NORMAL GAME race, measured on the original under DOSBox (two new sessions, the second watching a
    whole replay and a kept one to their ends, and the replays of 5a / 5b's sessions): the race's 0.5 s fade-out after the end
    screen, the whole race again from its first frame (the lights), the player's car from the replay posts (the end camera's
    placement, every post change a cut with a DLSS/TAA and motion-blur reset), no HUD, the end screen's lines from the race's end,
    the R of GAMEH.FNT blinking 1.28 / 1.28 s bottom left, ENTER nothing, ESC and its end PLAY AGAIN?; the race's song again.
  - The remaster records what it draws (every car's states per frame, the contacts, the props: its own file, about 2.3 MB per
    minute of race for ten cars) instead of re-running the controls (the plan gives the evidence); every recorded frame is drawn
    again bit for bit (checked headless in the same process and in a new one).
  - The kept replays (K3): a total that enters a table keeps its replay as a numbered file in the S1 profile's folder (its R);
    a row that leaves takes its file; VIEW RECORDS' ENTER on an R row: LOADING, the replay, ESC or its end back to the records
    screen; files of another version or damaged are refused (the R is lost), a track or car not installed refused with a line.
  - Open after 6 (plan, "Open points"): the R's phase (the original's runs on a clock of its own); the engines heard from the
    camera (R13, increment 9).
- **Increment 7 is split in two. 7a is done** (plan `docs/plans/20261204_083627_s1_front_inc7a_time_attack.md`; video
  `docs/videos/20261204_094412_s1_front_inc7a_time_attack.mp4`):
  - The SPECIAL MODES page and TIME ATTACK's NEW / RESUME page as the original's letter-cube pages, measured on the original under
    DOSBox (its sounds, NEW / RESUME keeping its line, ESC back one page, NEW / RESUME to the name ring and back); CONE CARNAGE
    and SLALOM are not shown until 7b brings their prop layouts and knock-over cones (S1-070; owner decision 9).
  - Owner decisions 9 and 10 (section 6) applied: TRACK SELECTION, CAR SELECTION, VIEW RECORDS and SPECIAL MODES show only what
    can be played (the refusal lines of tracks and cars are gone); S1 races keep the shared HUD setting.
  - TIME ATTACK (measured: one session; its pages, NEW, a finished run and its ghost, YES, RESUME with and without a file, ESC):
    one lap alone with the start lights, from the 9th place without a ghost, the kept run as the ghost from its own place and
    the run from the other of the last two, the BEST LAP clock at the ghost's time (0 without), POSITION 2 while the ghost leads;
    YOU MADE IT! / TRY AGAIN / TIME OVER for 5.02 s with the end camera; a run that beat the ghost kept as the track's ghost at
    the end screen's end; PLAY AGAIN? without a replay (YES against the ghost now kept, NO the main page on SPECIAL MODES); no
    record entered.
  - The ghost is the remaster's own recording of what the run drew (`s1_ghost_t<n>.s1gh` next to the S1 profile, 6's file
    plumbing, a version and refusals), drawn with the scene's ghost draws: nothing simulates it, nothing collides with it
    (checked to the bit). No content change.
  - Open after 7a (plan, "Open points"): the ghost's look and car on the original (not seen on screen in the session), TRY
    AGAIN's place (inferred), what NEW does to a faster kept ghost (here: a finished NEW run is always kept).
- Still open: the owner has to accept the widescreen picture extensions at 21:9. (The default for tracks and cars that are
  not installed was decided: not shown, owner decision 9.)

| # | Increment | Done when | Effort |
|---|---|---|---|
| 0 | **Front-end HD asset generation** (section 3.3). A new recipe stage reads GRAF, MENU and LOCAL (plus GEN's menu tables and MENU1-9.RAW) and writes: the HD menu atlas (Real-ESRGAN x4, alpha bleed, shade fonts plus ramp tables); the HD pictures with deterministic side extensions; the menu 3D content file with HD letter and material textures. CAM and RPL splines are added to the MAP1 content. Texts are read at run time. | The installer validates the new outputs and receipts, and `tse.exe --install-check` lists them. CPU previews show every logo, font ramp and extended picture at 16:9, 16:10 and 21:9. Nothing derived is tracked by git. | 4-6 |
| 1 | **Selector and S1 boot with the intro logos, on the engine.** The title screen becomes SCREAMER / SCREAMER 2 / SCREAMER RALLY / SCREAMER WORLD / SETTINGS (frozen games greyed). SCREAMER starts the attract race on MAP1 in the full GPU race scene (no player, track sky, RT and post). The 0.5 s fade in and the 1 s skip fade happen in the post stage. The Virgin PRESENTS, Graffiti PRODUCTION and SCREAMER logos and the 4 s credit blocks are drawn in the overlay, in the 4:3 layout frame with slides from the real screen edges. CD track 02 plays. ESC / ENTER / SPACE / pad skip to a placeholder S1 main page. | A headless timeline test checks the block order and timings, and CPU overlay previews at 16:9 and 21:9. A GPU video is compared with DOSBox `nav_00_intro.png` (centre 4:3 region). ESC from S1 returns to the selector. | 4-5 |
| 2 | **Attract cameras and the attract loop** (done). Per-car trackside posts from CAM.SPL with the close-in codes and the original lens (Hor+); a car change every 10 s; fly-across; DLSS history reset at each cut. 30 s idle on the main page returns to the attract on the next track of the rotation (persisted; MAP1 only until more tracks are installed). | A test logs camera changes against the 10 s rule. A video with no smear at cuts is compared with a DOSBox recording of the intro. A menu-test script checks the idle return. | 2-3 |
| 3 | **The original menu scene on the GPU: MAIN and OPTIONS** (3a done: the scene, the pages, their transitions; 3b pending: menu sounds, the options' effects, VIEW RECORDS). A menu scene path in the renderer: background picture layer, letter-cube meshes with motion vectors, a faithful material setting with key light, bloom and motion blur, the menu camera, fly-in, ripple, turn-away and pull-back. Fades and darkening in the post stage; ramp text and the sliding logos in the overlay; menu sounds; no-wrap lists; CD track 03. OPTIONS: DIFFICULTY, LAP NUMBER 3/5/10/25, SPEECH, MUSIC (DETAIL shown as in the original, setting the view distance; decision 7), VIEW RECORDS (placeholder). NETWORK GAME shows NETWORK NOT FOUND. | A GPU screenshot side by side with `nav_01_main_menu.png` (centre 4:3 region, and full 16:9 / 21:9 frames). `--menu-test` scripts cover every page and item. A frame cap is in place in the menus. | 8-11 |
| 4 | **Name, track and car screens to a classic Normal Game.** In the menu scene: the name ring, the AMAP track maquettes and the car row (menu models or HD race cars, owner's call) with shadows and reflections. Overlay: the texts, bars and arrows. Then the LOADnH loading picture, held until the race is ready, and the race fading in; the race with the chosen laps and difficulty. A fresh original-style S1 profile (name GRA, three tracks, default records, original option defaults) is persisted in the remaster's own profile. The original's `CONFIG/CHOICE.DAT` is not read (owner decision 5). | MAIN, NAME, TRACK, CAR, LOADING and a race on MAP1 with the Shadow, each screen compared with `nav_02..04`. Profile round-trip test. | 5-7 |
| 5 | **End of race, PLAY AGAIN?, records** (5a done: the start lights, the end screen, the end camera, PLAY AGAIN?; 5b: the records, BEST LAP, VIEW RECORDS). The original end texts (GREAT! / ordinal POSITION / time, TIME OVER) for 5 s on the RPL trackside camera; ESC in race = PLAY AGAIN? with the darkening done in the post stage; YES restarts without loading; the BEST LAP clock as the record to beat; 5+5 record tables with names; the VIEW RECORDS screens over the LOADnH pictures. | Headless races for the finished, time-over and ESC paths. A records-table round-trip test. CPU previews and GPU screenshots of each end variant. | 4-5 |
| 6 | **Replay** (done). The finished normal race shown again from its recorded states on trackside cameras with cuts (DLSS resets), without the HUD, with the blinking R, skippable. A replay is kept with its record and played from VIEW RECORDS. | A divergence check (replayed positions against the race over a whole race: exact), plus a video with clean cuts. | 4-6 |
| 7 | **Special modes** (7a done: the SPECIAL MODES page and Time Attack; 7b: Cone Carnage and Slalom). Time Attack (one lap, NEW/RESUME, whole-run ghost alternating the last two slots, YOU MADE IT! / TRY AGAIN), Cone Carnage, Slalom (knockable props, gates, carnage bonus, PERFECT!). Needs knockable props in the race. | Robot runs per mode log every time added. End screens shown. PLAY AGAIN? without a replay. | 5-7 |
| 8 | **Championship and unlocks.** Four leagues; stage screens over the HD CHAMP pictures (overlay with darkened boxes); standings, points and targets; early failure; NEW/RESUME; track levels; the Bullet; reversed tracks (MAPnI); AFTERBURNER; cheats, including the post-stage picture flips. "Unlock all" exists only as a hidden developer launch option, never in the menus (owner decision 5). Needs tracks 2-6, MAPnI and all cars installed. | Scripted championships with forced results (a test hook) through the league-won, lost, out-of-reach and all-won paths; unlock state persisted. | 6-8 |
| 9 | **Audio completion and the CD player.** Race effects, commentary with the SPEECH option, the CD player screen (P: overlay panel over the darkened race) with the three volumes. | WAV-capture tests per event, a commentary event log, the CD player screen screenshot. | 6-9 |
| 10 | **Original FM music without the CD image** (owner decision 3). The original's song order played from MUSIC.DAT (HMI MIDI and AdLib banks) through an OPL emulation of the project's own specification, or a licence-cleared one. CD tracks are used whenever the image is present, as the original does. Could move before increment 1 if a user without the CD image must hear the attract and menu music early. | Headless WAV render of all seven songs (no lost notes, no clipping, loop points), and the menu, attract and race slots verified with the CD image absent. | 4-6 |

The total is roughly 52-74 agent-days. The owner's decisions add about 4-6 (the FM music path). The GPU adaptation adds about 11-14 (mostly the menu scene path in increment
3, plus the asset generation, the post-stage fades and darkening, and the widescreen checks).
Increments 0-5 make the S1 front end and Normal Game complete on MAP1. Increments 6-10 follow as the
content cards (tracks 2-6, cars, manual gearbox, original AI) land.

## 6. Decisions (owner, 2026-12-03; 9-10: 2026-12-04)

1. **The flyby.** The "flyby" is the original attract race filmed by the trackside cameras (I1-I2).
   There is no separate fly-through to build.
2. **Widescreen: fill the whole screen, no pillarbox bars.** The 3D scenes (attract race, letter-cube
   menu scene, model views) render full-screen at the native aspect ratio. The 2D elements (logos,
   credits, menu items, HUD) are placed at modern resolution so the screen is filled as the original
   intended (section 3.1: centred, edge-anchored or extended to full width by role; full-screen
   pictures extended from their own edges).
3. **Music.** The CD tracks are used when the CD image is available, as the original does: CD 02 for
   the attract, CD 03 for the menus, each track's own song in races. Without the image, the
   original's own FM music from `DATA/MUSIC.DAT` plays in the same song order (increment 10). The
   "new songs" stay a remaster option in the shared Settings.
4. **NETWORK GAME.** The S1 main page shows NETWORK GAME as the original does, with its NETWORK NOT
   FOUND behaviour (P9, increment 3). Multiplayer itself stays frozen. The remaster's own
   multiplayer has no separate selector entry (decision 8).
5. **Profile.** S1 starts a fresh original-style profile (name GRA, three tracks, default records,
   original option defaults), kept in the remaster's own profile. There is no import of the
   original's `CONFIG/CHOICE.DAT`. "Unlock all" exists only as a hidden developer launch option,
   never in the menus (increment 8).
6. **Car selection models.** The car screen shows the HD race cars (the same models driven in races,
   e.g. the reconstructed Shadow) at the original screen's placement, framing, turning rate and
   stats bars, not the menu's own low-detail models (increment 4).
7. **DETAIL.** OPTIONS keeps DETAIL LOW / MID / HI exactly as in the original, with its original
   meaning: it sets how far the scenery is drawn (and LOW drops moving scenery). The modern quality
   settings (resolution, DLSS, ray tracing, HD quality) stay in the selector's shared Settings and
   are independent of it (increment 3).
8. **Multiplayer entry.** The selector has no separate multiplayer entry. Multiplayer lives inside
   each original game's own NETWORK GAME entry (today NETWORK NOT FOUND, as multiplayer is frozen);
   Screamer World keeps its own entry in its menu.
9. **What cannot be played is not shown (2026-12-04).** Unavailable items are hidden, not shown and refused. TRACK
   SELECTION shows only the tracks that are both unlocked (the original rule) and installed (with MAP1 alone one track; the
   arrows only point towards other shown tracks, as measured). CAR SELECTION shows only drivable cars: unlocked, with the HD
   model and classic driving data installed, and automatic until a manual gearbox exists (today the Shadow automatic alone).
   VIEW RECORDS lists only installed tracks; the records of the others stay stored in the profile. SPECIAL MODES offers TIME
   ATTACK alone until CONE CARNAGE and SLALOM exist (increment 7b). The refusal lines that became unreachable (TRACK NOT
   INSTALLED and CAR NOT INSTALLED on the rows, MANUAL GEARBOX NOT AVAILABLE, CAR LOCKED) are gone; the profile's unlock level
   and its last track and car stay kept, and a stored choice no longer shown falls back to the first shown item. A kept replay
   whose track file or car is no longer the installed one is still refused cleanly on its records screen; the rows of a track
   that is not installed are not reachable. Applied in increment 7a.
10. **HUD (2026-12-04).** S1 races do not force the flat HUD: they keep following the shared HUD setting (its slight 3D by
    default, `flat` the exact original look), as since increment 5b. No change.

### Measured on the original (DOSBox runtime harness, 2026-12-03)

Evidence: `sc/work/agent_s1_runtime/20261202_2345/findings_phase3.md` and `p3/` (local only).

- **ESC.** On the main menu ESC quits to DOS at once (no confirmation; the profile is saved on the
  way out). In the intro/attract it fades to black (about 0.7 s), then the main menu fades in
  (about 1.6 s). Everywhere else ESC goes back one page: OPTIONS and SPECIAL MODES return to the
  main menu with the cursor kept; the name ring returns to the main menu; track returns to the name
  ring; car returns to track. In the remaster, "quit to DOS" becomes "back to the game selector".
- **Idle.** The main menu returns to an attract race about 29-30 s after its fade-in completes. The
  attract runs about 96 s, then the menu again, then the next attract on another track (MAP1-MAP5
  observed). The DAC recordings re-read for increment 2 give 29.8 and 29.85 s after the fade-in completes, then a 0.5 s linear
  fade to black and the attract's 0.5 s fade-in.
- **Grid.** In a Normal Game the player starts 10th: the rear row, right column, exactly on the start
  node of the track's last OPP spline (spline 9). Opponent i starts on spline i's start node.
- **View keys.** F1 = bumper (view 0), F2 = cockpit with dashboard (view 1), F3 = near chase (view
  2, the default), F4 = far chase (view 6). No other key changes the view. Keys are ignored while a
  view blend runs. The last choice persists across PLAY AGAIN, new races and restarts (profile). A
  fresh profile starts in view 2. This corrects spec_feel.md, which assumed F3-F6; the classic
  camera currently uses key C (CAM-02) and should move to F1-F4 in the S1 front end.
- **Palette.** No palette cycling anywhere (intro, attract, menus, races, PLAY AGAIN?); only fades
  (race in about 0.3 s, page switch about 0.3 s, name ring about 0.8 s). The darkened PLAY AGAIN?
  scene uses darker colours, not a palette effect. The menu palette is the track palette with small
  variants per page.
- **Defaults.** OPTIONS: HI DETAIL, DIFF. NORMAL, LAP NUMBER 3, SPEECH ON, MUSIC ON. SPECIAL MODES:
  TIME ATTACK, CONE CARNAGE, SLALOM.

- **Attract cameras** (increment 2, `sc/work/agent_s1_front/20261203_inc2/dosbox/`, guest memory of the boot attract on
  MAP1 and the next one on MAP2, read only, no key sent). Nine camera records, one per opponent (cars 0-8); the tenth
  grid slot (the player's) drives but has no camera and is never filmed. A car's post is the CAM post nearest to it in
  plan; the post height's last digit is its close-in code (0 never, 1 always, 2 while the car moves away, 4 while it
  comes nearer), the camera closing in to 1490 units from the car's place one 50 Hz step later. The filmed car changes
  every 10.02 s (first at 9.38 s after the cars set off) to the next car in grid order at another post (18 of 18), and
  the picture keeps the previous car until the next cut of either camera (0.03-3.08 s). Post changes are cuts (99 of
  99); close-in changes at the same post jump the camera's place and the rendered camera eases over it (0.95 per 1/50
  s, 18 of 18). The lens is the race projection (focal 256 px of 400 lines, the car's road point 65 % down). A fresh
  profile's boot attract runs on MAP1, the next on MAP2.

- **Menu pages** (increment 3a, `sc/work/agent_s1_front/20261203_inc3a/dosbox/`, one 137 s session of a fresh copy:
  the attract skipped, 56 keys through MAIN, OPTIONS, NETWORK GAME, the name ring and CHAMPIONSHIP, guest memory read only,
  DOSBox in front by itself). The menu runs at 50 frames per second. Camera at z 4100 looking along -z with the race lens;
  rows 768 units apart around y -608, letters 640 apart, the first letter at +x; the chosen line at 0, the others turned
  1024 of 2048 about x; a line change turns both lines at 4100 units/s (0.25 s); ENTER changes a value (a quarter turn,
  the word swapped, back), LEFT and RIGHT do nothing; the depth ripple 150 units, 0.670 s with a phase wave over the page,
  the chosen line 2.675 s in phase. Five page entries alternate two fly-in styles (the page as a block from far behind,
  0.935 s; each line as an arc from in front, 0.85-1.02 s). Between the pages no palette fade; from outside them a 1.6 s
  fade-in with the logos (700 and 1400 units/s, at rest after 1.063 s); leaving for a game screen the camera pulls back
  (z 4100 + 19590 (1 - e^(-t/0.523))) and rolls at 180 degrees/s while the picture fades out in 0.5 s. NETWORK NOT FOUND
  (MENUH.FNT/0 at (171, 380), ramp 2) blinks 0.79 s on, 0.50 s off on a free-running clock until the next key.
  CHAMPIONSHIP opens NEW / RESUME. OPTIONS values: HI -> LOW -> MID, NORMAL -> PRO -> ROOKIE, 3 -> 5 -> 10 -> 25, ON <-> OFF.

- **Name ring and track row** (increment 4a, `sc/work/agent_s1_front/20261204_inc4a/dosbox/` and increment 3a's recording,
  guest memory read only): the ring of 26 cubes at radius 3500, 160 up, A at angle 0; the drop-in from 2900 / 2400 up in
  arcs of 0.9 s, 0.0408 s apart from A; the camera at 4500, 1800 up, pitch -204 of 2048, walking 8 letters a second in a
  straight line; the chosen letter turning at 4100 of 2048 per second; the alphabet round past A and Z, the positions
  not; the row's maquettes 40000 apart, depth 2900, turning 256 of 2048 per second from 512; its camera 4800 up at depth
  13000, sliding 1 - (1 - t / 1.053 s)^4; a fresh copy's row stops at the third track; the screens change at a black
  frame and fade in over 0.67 s; sounds as in M4.

- **Car row, LOADING and the race start** (increment 4b, `sc/work/agent_s1_front/20261204_inc4b/dosbox/` and 4a's session 2,
  guest memory read only): fourteen car records 512 bytes apart from guest 0x9C2B8, entry k on menu model k / 2 + 1 at
  (-4000 k, 0, 2900), all turning 512 of 2048 per second from 512; the camera block at (-4000 k, 500, 4100), pitch -128;
  the slide 1 - (1 - t / 1.053 s)^4; a second press 0.12 s after a move not taken, a 1.5 s hold one move; a fresh copy's
  row stops at the twelfth car; MENU7 per move, everything else silent; the displayed frame is the back buffer from guest
  0xDC60; LOADING appears at once with the track's picture, is held while loading, fades out over 0.5 s, then the race
  fades in over 0.5 s; after PLAY AGAIN? NO the main page opens with MENU1.

- **Race start, race end and PLAY AGAIN?** (increment 5a, `sc/work/agent_s1_front/20261204_inc5a/dosbox/` and 4b's session 3,
  guest memory read only, keys like a player's): the start light sprite steps every 2 s from the race's start (its clock
  restarts with the fade-in), green at 6 s = GO, gone at 8 s, at (240, 108); out of time 15 s after GO with the car
  stopped; the end screen's lines in GAMEH.FNT/0 (ramp 2) at y 180 / 240, centred at 2 floor((320 - w / 2) / 2), the HUD
  kept, the race running on, 5.02 s, ENTER ignored; the end camera from the next frame at the RPL post nearest the car,
  1500 units from it, flying across at 0.95 per 1/50 s; after a finished race a 0.5 s fade and the replay (ENTER ignored,
  ESC: PLAY AGAIN?); PLAY AGAIN? 0.33 s after the race stops, the 3D picture x 0.42 (0.75 three times), PLAY AGAIN? / YES
  / NO at y 104 / 184 / 244, ramps 2 and 14, the choice blinking 0.16 / 0.16 s dim first, YES first, all keys silent, ESC
  = NO; a 0.5 s linear fade; YES restarts the race 0.05 s later with no LOADING; the CD song plays on until the race is
  left. Not reached: first place (GREAT!).

- **Race HUD, clocks and records** (increment 5b, `sc/work/agent_s1_front/20261204_inc5b/dosbox/` (two sessions) and 5a's session,
  guest memory read only, keys like a player's): every HUD text at the overlay's places (exact glyph matches); TOTAL and LAP
  TIME from the first crossing of the line (5.34 s after GO from the last grid place on MAP1, the checkpoint clock's first
  refill), the laps at the line; at the finish TOTAL stops at the total, LAP TIME shows 00:00:00, LAP, POSITION and the
  checkpoint clock stop, the outside-view instruments go when the end camera reaches its place; BEST LAP starts at the track's
  lap record (fresh 03:00:00) and takes every faster lap; after PLAY AGAIN?'s YES it starts at the last finished race's best
  lap, even slower than the record (00:37:48 against 00:34:48); the record tables (six tracks x 5 laps of 180 s and 5 totals of
  900 s under GRA) take a finished race's best lap and 3-lap total, with the name, when PLAY AGAIN? is answered, the totals with
  their replay's number shown as R; VIEW RECORDS: the six tracks' letter-cube page, each track's screen over its LOADnH with
  the box (96, 72)-(548, 392) darkened x 0.553 (0.75 twice), the name MENUH.FNT/3 at y 4, the headings /0 at 80 and 240, the
  rows /1 fixed pitch 17 cells from x 166 at 120 + 20 k and 280 + 20 k, ramp 0 and the chosen total ramp 1; the pages leave
  (pull-back, 0.5 s) and the screen fades in over 0.5 s; ESC black at once, the list from outside; ENTER on an R total plays
  its replay.

- **Replay** (increment 6, `sc/work/agent_s1_front/20261204_inc6/dosbox/` (two sessions; the second watched a whole replay and a
  kept one to their ends) and the replays of 5a / 5b's sessions, guest memory read only, keys like a player's): after a finished
  race the end screen's 5.02 s, the race stopped, a 0.5 s fade-out, about 0.1 s black, the replay fading in over 0.5 s from the
  race's first frame (the clock from 0, the lights' 6 s); the player's car alone, from the RPL post nearest it in plan, 1500 units
  from it toward the post, placed at once, every change of post a cut (2800-3360 units); no instruments, clocks or radar; from the
  race's end the end screen's lines at their places; the R (GAMEH.FNT/0, ramp 6, cell (16, 340)) lit 1.28 s and dark 1.28 s
  (period 2.560 s over 48 periods, its phase its own); ENTER nothing; ESC, and its last frame, PLAY AGAIN? 0.33 s later; the
  race's song again from its start. ENTER on an R total: a black frame, LOADING at once, its 0.5 s fade-out, the replay; ESC
  or its end: stopped, 0.33 s later a 0.5 s fade-out, black, the records screen fading in over 0.5 s with the menu song. A race
  out of time or left has no replay. The game keeps a total's replay as a numbered file.

- **Special modes and TIME ATTACK** (increment 7a, `sc/work/agent_s1_front/20261204_inc7a/dosbox/` (one session), guest memory read
  only, keys like a player's, the REPLAYS folder listed only): SPECIAL MODES opens its page of three lines with MENU1 (no
  pull-back), MENU2 its lines, ESC back to the main page on SPECIAL MODES; TIME ATTACK its NEW / RESUME page (MENU1; the line kept
  across visits; ESC back to SPECIAL MODES); NEW, RESUME and CONE CARNAGE leave the pages (MENU4, the pull-back) for the name ring,
  whose ESC returns to the page it came from; the run: one lap alone after the 6 s lights, the player at the start of the ninth
  racing line without a ghost (-800 0 -18500 on MAP1), of the tenth with one, the ghost (a second car record) at the kept run's
  places on the run's clock from its own start, POSITION 2 while it leads, BEST LAP 00:00:00 without a ghost (still after the
  finish) and the ghost's time with one; YOU MADE IT! (GAME.TXT 14) alone at y 180, ramp 2, 5.02 s, the end camera, the car braked
  to a stop; the ghost file written at the end screen's end, then PLAY AGAIN? (no replay); YES: the 0.5 s fade and the run again
  against it; NO: the main page on SPECIAL MODES; the record tables untouched.

No open points remain from this inventory.
