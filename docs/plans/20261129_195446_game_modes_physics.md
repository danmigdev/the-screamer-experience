# Game modes and unified physics: proposal

Created 2026-11-29 19:54. Status: **approved by the user ("all ok", 20:00)**: Screamer 3 = Rally; one Rally-derived physics with per-game presets and a Classic fallback; Classic/Remastered per original game; first World modes Quick Race, Time Trial, World Tour.

## User request

"dobbiamo anche pianificare le modalità di gioco, io direi di avere un menu iniziale in cui
scegliere se giocare a screamer 1 2 o 3 oppure la versione screamer world in diverse modalità.
La cosa sicura è che la fisica va adeguata da screamer 3 a ritroso, che mi sembra più
avanzata, in modo da avere anche i salti."

"Screamer 3" is taken to mean Screamer Rally (1997), the third game in the series.

## 1. Start menu

```
OPENSCREAMER
 ├─ SCREAMER (1995)        6 tracks + variants (reverse, mirror, alternative routes), S1 cars
 ├─ SCREAMER 2 (1996)      7 tracks (day/night), league cars + bonus cars
 ├─ SCREAMER RALLY (1997)  7 stages, 5 rally cars
 ├─ SCREAMER WORLD         everything together: world routes, any track with any car
 ├─ MULTIPLAYER            host / join (LAN, 127.0.0.1 tested), any game or World
 └─ OPTIONS                graphics, weather and time, assists, controls, audio (last phase)
```

Each of the three original games:
- **Its own modes**, read from its menu data (S1 MENU.DTR, S2 GRAF/MENU, Rally MISC/MENU) and
  reproduced: single race, championship or league, time trial, and any special modes the
  data shows.
- **Its own cars and tracks only**, with its original HUD (S1 is done; S2 and Rally HUD art
  still to decode: GAMEc / GAMEH sprites).
- **A "Classic / Remastered" switch:**
  - Classic: original textures, no RT, original-looking sky, fixed noon, original music from
    the user's CD;
  - Remastered: all the new graphics (HD and photoreal textures, RT shadows, reflections,
    glass, vegetation, weather, cockpits, effects, damage).

## 2. Screamer World modes

| Mode | Content |
|---|---|
| World Tour | the 5 OutRun-style routes (USA, Europe from southern Italy, Asia with India and Russia, South America, Africa): clock, checkpoints, forks, route map; best times per destination |
| Grand Tour | the 5 routes back to back, with total time and a world map |
| Quick Race | any track from any game, any car from any game, number of laps, opponents, time of day, weather |
| World Championship | a season of races across the three games' tracks and the routes, with points |
| Time Trial | best laps with a ghost car; per-track records |
| Rally Stages | point-to-point timed stages (Rally stages and cut legs), one car at a time, surfaces matter |
| Free Drive | any track or route, no opponents, free time and weather (good for photos and videos) |
| Multiplayer | any of the above with friends (host / join) |
| Custom | contributors' content packs and the track builder's generated tracks |

## 3. Unified physics, derived from Screamer Rally

### Today
- The AI uses a kinematic racing-line model: cars follow their line with lateral offsets.
- Collisions are added on top (feat/physics), with per-wheel suspension for the drawn pose.
- The player uses an arcade driving model (`IDrivingModel`) that keeps the car on the road.
- Real jumps are not possible: cars are pinned to the road surface or the racing line.

### What the data offers
- **Screamer Rally:**
  - CARS.DTR: per car max speed, drive layout (4WD 50/50, front drive), acceleration, grip;
  - ROAD KINDS per track: grip per tyre type (slick / rain / snow), bumpiness and smoke per
    surface, plus a surface id on every road piece.
- **Screamer 2:** ROAD KINDS too (asphalt, grass, dirt, mud, river, sand, snow, cobble...),
  with grip dry / rain / snow.
- **Screamer 1:** fewer parameters. Map its cars and surfaces onto the Rally model, by
  material class (photoreal classification) and by measured lap times.

### The proposed model (one model for player and AI, three feel presets)
1. **Rigid body with 4 wheels:**
   - mass and inertia from the car's size;
   - spring-damper suspension per wheel (the existing suspension, now driving the body, not
     only the drawn pose);
   - tyre forces from slip with a simple friction curve: grip = car grip × surface grip
     (tyre type, wetness) × load;
   - drive layout FWD / RWD / 4WD;
   - weight transfer under braking and acceleration;
   - downforce.
2. **Airborne phase and jumps:** ballistic flight with drag and a little air control, a
   landing that compresses the suspension (impulse, sparks or dust, damage on hard landings),
   and correct behaviour on Rally crests and S1 ramps (e.g. the MAP5 ramp).
3. **Surfaces:** each road piece gets its surface id. For S1 tracks, from material
   classification. Grip, bumpiness (wheel noise on the suspension), smoke and dust type,
   tyre marks and sound come from the surface. Rain wetness scales grip, as today's wet
   driving does.
4. **AI on the same model:** a controller that steers, accelerates and brakes along the
   racing lines towards target speeds computed from the line's curvature and the surface
   grip, with racing manners kept from feat/physics. AI cars jump, slide and crash like
   the player.
5. **Assists:** stability, traction control and ABS per difficulty, so Classic and arcade
   feel stay possible.
6. **Feel presets per game:**
   - Screamer 1: grippy arcade, high speeds, small jumps;
   - Screamer 2: arcade with more slide;
   - Rally: loose surfaces, big jumps, tyre choice.
   World uses the car's own game preset.
7. **Determinism:** fixed 120 Hz step, the same on every peer for multiplayer
   (host-authoritative as today).
8. **Migration:** keep today's model as "Classic physics" behind an option until the new one
   matches lap times and stability. All hooks (effects, damage, scorch, environment damage,
   cockpit) read the body pose and wheel contacts, so they carry over.

### Steps (CPU first, GPU checks after each)
1. Decode the remaining physics data: Rally CARS.DTR fields in full, ROAD KINDS columns; the
   S2 car parameters; S1 car stats from the menus or executable. A table per car.
2. Surface ids for every track. S1: from the photoreal material classes plus the racing
   lines' road faces.
3. Vehicle model and tests, headless: straight-line acceleration and top speed per car
   against the data, braking distances, skid pad, jump tests (Rally crests, MAP5 ramp),
   landing stability, rain.
4. AI controller on the new model: lap times close to today's on S1 (within about 3-5 %),
   no wall hits in normal racing, sensible overtaking.
5. Player driving with keyboard and pad, and assists.
6. Multiplayer sync, cockpit and effects hooks, damage on landings.
7. GPU turn: videos of jumps, rally stages on gravel and snow, a pack race, the cockpit
   view over crests.

## 4. Menu and front end

- A 3D or stylised menu in the Remastered style, with each game's original menu art behind
  its section when decoded (S1 MENU.DAT, S2 MENUtc 3D menu scenes, Rally menu pictures).
- Car and track selection with orbiting previews; a weather and time picker; a route picker
  with the world map for World Tour.
- Controller and keyboard navigation; settings saved locally.

## 5. Order of work (proposal)

1. Physics data decoding (CPU), in parallel with the menu skeleton (CPU).
2. Vehicle model plus headless tests (CPU), then the AI on it (CPU).
3. GPU turn: jumps and feel; tuning per preset.
4. Modes: Quick Race and Time Trial first, then World Tour (existing routes), then
   Championships, Rally Stages, Grand Tour.
5. The three original games' own modes and HUDs (S2 and Rally HUD decoding).
6. Multiplayer for every mode.
7. Music last (as the user asked).

## Decisions (for the user)

1. Is "Screamer 3" Screamer Rally? (assumed yes)
2. Physics: one Rally-derived model for every game with per-game feel presets, keeping today's
   model as a "Classic physics" option for a while?
3. Does each original game get a Classic / Remastered switch?
4. Which World modes first? Proposed: Quick Race, Time Trial, World Tour.
