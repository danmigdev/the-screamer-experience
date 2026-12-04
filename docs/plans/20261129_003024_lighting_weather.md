# Day/night cycle, car headlights as real lights, weather, sky, wet driving

Created: 2026-11-29 00:30. Updated: 2026-11-29 17:30 (GPU turn).
Status: merged into integration (merge 13); GPU turn done on the integrated build (branch
feat/lighting-tuning, see "GPU turn"): debug layer clean, noon identity, presets tuned on screen,
moon of the night, fog banks, rain and fog together, timings, videos.
Branch: feat/lighting-weather (worktree wt/lighting-weather), based on dff00fe; not rebased.
GPU turn: feat/lighting-tuning (worktree wt/lighting-tuning) from integration 987f1cd.

## Goal

1. Time of day: sun on its daily arc, moon with phases, stars, analytic twilight over the painted
   sky, fog following the sky. Day = authentic unlit look, unchanged; dusk / night / clouds
   progressively switch to texture * (ambient + sun or moon * RT visibility + local lights).
2. Car headlights as real lights: spot lights with RT shadows, light list of the nearest cars,
   emissive lenses, realistic brake lights (bright lamp faces, halo, red light on the road
   behind at night and in fog, tail lights dim at night).
3. Weather at any time of day: clear, cloudy, overcast, rain (wet road), fog, dynamic. Only rain
   wets the road; covered ground stays dry. Rain streaks, spray, wind.
4. Per-track skies (sunrise / sunset tracks, night city), sky runs (also for coast-to-coast).
5. Rain changes the driving of the AI cars.

User requests, in order:
- "aggiungi anche la nebbia tra le condizioni meteo": fog weather, F11 cycles the weather.
- "l'asfalto riflette solo in pioggia": wetness 0 by default, only rain raises it, with wetting
  and drying; fog and overcast never wet the road.
- Brake lights: glow, halo, red light behind at night / in fog, dim tail lights.
- Headlights as real spot lights with RT shadows; day / night cycle with sun, moon, stars.

### User requests 05:55-06:10

"sarebbe bello vedere le stelle e la luna nel cielo notturno e le condizioni meteo verificarsi
in qualsiasi momento del giorno e vedere il sole sorgere e tramontare in alcune piste":
1. Night sky: power-law star field with colours, faint Milky Way, twinkle near the horizon only,
   fading with the sky brightness, hidden by clouds and fog, turning with the celestial sphere;
   moon with the correct phase (sun-moon geometry, changes day by day or `--moon-phase`),
   surface (maria, craters), halo (stronger in haze), moonlight with RT shadows, pale by day.
2. Sun: visible disc and glow, analytic sky by sun elevation (warm low sun, horizon glow, purple
   belt), long shadows (RT), the painted sky blended (its clouds kept and tinted), noon / clear
   identical; per-track latitude and sky heading.
3. Weather independent of the time; `--weather dynamic` (Markov chain over clear, cloudy,
   overcast, rain, fog, time-of-day odds, smooth transitions); wetness only from rain; F11
   still forces a weather.
4. Per-track sky table (start time, cycle speed, weather mode): MAP5 sunset over the sea, MAP6
   sunrise over the desert, MAP4 night with moon and stars; merge note for coast-to-coast.
5. CPU checks: sun / moon / star visibility over 24 h per track, moon phase over a month,
   dynamic-weather timeline with wetness. 6. Deferred: sunrise time-lapse, sunset over the sea,
   night sky, dynamic weather during a race.

Also: "coast to coast anche di notte" (the coast-to-coast route drivable at night: Environment
API ready, integration recipe in the merge notes) and "la pioggia condiziona lo stile di guida"
(see "Wet driving").

## Rules of this run

No GPU (another agent renders): no window, no D3D12 device, no screenshots or videos. Builds at
below-normal priority, one at a time. Generated files only under `work\agent_lighting\`.

## State found after the crash (00:56)

Uncommitted, 721 lines (+ Environment.*, WeatherFx.*): read through, nothing cut off, compiled
with no warnings, committed as 65ace12. It had: an Environment (clear / rain / fog, sun keyframes
by elevation, lighting blend), lamps found on the car textures (FindLamps), a b2 light buffer
with RT-shadowed spot lights, sky tint / glow / stars / moon, wet look with a sheen
placeholder, rain streak and lamp glow overlay passes, F10 / F11 and options. None of the plan
steps was ticked.

## Design as built

### Environment (src/Environment.*)

- `Environment` (state: clock, weather amounts, wind, dynamic weather, sky geometry, skyline)
  -> `Compute(baseFog, baseDensity)` -> `EnvironmentParams` per frame. The base fog / density
  are the scene's (per leg on a coast-to-coast course).
- Every look value is a `LookParams` entry (X-macro): `--look k=v,...`, `--look-file`,
  `--look-list` (75 values: lamps, glows, wet look, sky, moon, stars, weather, wind, wet grip).
- Sky geometry: latitude (default 45) and heading per track. The sun moves 15 degrees of hour
  angle per hour on the arc of declination `latitude - (90 - 33.5)`, so the noon elevation is
  always the original 33.5 degrees and the noon vector is the original sun bit for bit with
  heading 0 (valid for 33.5..79.9 degrees). Sunrise / sunset at -0.83 degrees (45 N: 6.70 h /
  17.30 h). The heading turns the whole sky.
- Moon: phase at the clock origin (`--moon-phase`, default 0.4 waxing gibbous) advancing
  1/29.53 per day; elongation lambda = 2 pi phase; hour angle = sun's - lambda (rises later
  every day); declination = sun's * cos(lambda) (a winter full moon rides high); lit fraction
  (1 - cos lambda) / 2. Moonlight = dim cool key light (with RT shadows) while the sun is below
  -4 degrees, by lit fraction^0.7 and moon height.
- Stars: world -> celestial rotation turning once per sidereal day (23.934 h); visibility by sun
  elevation (-5..-12 degrees), x (1 - clouds), faint stars washed out by moonlight.
- Keyframes by sun elevation (15, 8, 3, 0, -4, -9, -16 degrees): sun colour, ambient, sky tint,
  horizon glow, lighting blend (0 above 15 degrees). Twilight ambient raised and moonlight
  faded over -4..-16 so the ground light falls monotonically from dusk into night (the first
  version dipped below the night level at -4: seen on the CPU plots, fixed).
- Analytic sky weight `skyModel`: 0 above 25 degrees, 1 below 10 (look skyModelHigh / Low).
- Weather: clear, cloudy (clouds 0.4), overcast (1), rain (clouds 1, rain 1), fog (fog 1,
  clouds 0.7), dynamic. Amounts fade with weatherFade (4 s; dynamic: dynamicFade 40 s) and snap
  to exactly 0 / 1 when settled. Clouds: grey ambient (overcastLight x clear-sky light), sun
  x overcastSun, desaturated and fogged sky, no stars, dimmed moon. Fog: density + 0.016 / m
  (~190 m visibility), neutral luminous grey at the horizon's brightness. Rain: density x 3.5.
- Wetness: follows the rain amount, wetting time constant 20 s, drying 90 s; only rain raises
  it (checked: clear, cloudy, overcast, fog stay at exactly 0).
- Dynamic weather (`--weather dynamic`, `--weather-seed`): Markov chain, rows
  clear -> cloudy .60 / overcast .25 / fog .15; cloudy -> clear .40 / overcast .40 / rain .12 /
  fog .08; overcast -> clear .08 / cloudy .35 / rain .45 / fog .12; rain -> cloudy .30 /
  overcast .60 / fog .10; fog -> clear .40 / cloudy .40 / overcast .20. Fog x(1 + 4 dawn)
  x(1 - 0.8 midday), rain x(1 + 0.6 afternoon). Hold 0.5..1.5 x mean (clear 240 s, cloudy 180,
  overcast 150, rain 150, fog 120) x weatherHold. Driven by the race clock: reproducible.
- Wind: calm / breezy / storm from the weather or `--wind`, or a strength 0..1; gusts; rain
  falls with it (~35 degree slant in a storm); default direction = feat/vegetation's (0.8, 0.6).
- Painted-night tracks (dark fog colour, MAP4): the lit model removes only 30 % (paintedNight
  0.7 kept), no sunset glow, lamps on at any hour; stars and moon stay.
- Lamp switch: headlights on with darkness or rain / fog; lamp light 0 by clear day (no light
  cast at noon), glows / emissive by day scaled by lampDay.
- `SetSkyline`: per panorama column the first row that is not sky (blue or bright-grey texels
  count as sky; clamped at the painted horizon, so a sea counts as horizon). Checked by eye on
  `work\agent_lighting\envdump\MAPn_env_sky.png` (MAP6 desert ridges, MAP5 islands over the sea).

### Shader (shaders/Scene.hlsl)

- FrameCB: the row `g_reflections, g_wetness, g_glass, g_reflectPad` exactly as
  feat/rt-reflections declares it, then this branch's block (sun / ambient / sky / moon /
  rain direction / look vectors), the sky block (true sun, analytic sky weight, sun disc, moon
  lit fraction, base fog, directional fog, celestial rows, star / moon looks) and the skyline
  (uint4 g_skyline[32]): 1120 bytes, stride 1280.
- Sky (`SkyEnvironment`): the painted panorama x lerp(sky tint, `SkyRatio`, skyMask x skyModel):
  `SkyRatio` = analytic sky now / analytic sky with the sun at its noon elevation (warm horizon
  towards a low sun, purple belt and Earth's shadow opposite after sunset, Mie glow), so the
  painted clouds stay and take the twilight colours; the skyline (silhouettes) takes the
  scene's sky tint. Then clouds desaturate it, horizon glow, sun disc + corona (key colour,
  near the horizon), stars, moon disc (phase from the true sun, maria / craters / limb
  darkening, halo stronger in haze, earthshine, pale over the blue by day), fog. Every term
  is gated by a weight that is 0 at noon / clear: the sky is bit for bit as before.
- `FogColorAlong(dir)`: towards a low sun and at night the fog takes the analytic sky's horizon
  colour in that direction (over the track's fog colour), so fog and sky meet without a seam;
  used by ApplyFog and the sky; 0 weight at noon.
- Lit model in `ShadeEnvironment` (after the original unlit colour with RT sun shadows):
  lerp(original, texel x (ambient + sun x RT visibility), blend), wet darkening, car lamps
  (`LocalLights`: smooth cone, range window, falloff 1 / (1 + k (d/R)^2), RT shadow ray accept-
  first-hit, low-beam cut-off, lens glow, Blinn-Phong highlight, wet-road streaks stretched
  along the view), lit lamp faces, wet sheen placeholder (skipped when g_reflections > 0.5),
  highlight roll-off. `LampBeams` / `LampScatter`: closed-form in-scattering of the lamps along
  the view ray (equi-angular, 3 samples per light, dithered) in fog / rain / at night, also over
  the sky. `EnvironmentLight(n)`, `EnvironmentLightAny()`, `GlintLight()` for feat/rt-reflections.
- `RainWetness`: ground faces (smoothstep(0.55, 0.7, n.y), the exporter's drivable rule) x
  puddle noise x an upward RT visibility ray towards where the rain comes from (80 m): covered
  ground (MAP1 tunnel, bridges, under trees) stays dry; plants never wet. The same value is
  meant for feat/rt-reflections' water film.

### Car lamps, light list, brake lights

- `ScreamerScene::FindLamps` at load: headlights = bright unsaturated texels on forward nose
  faces (nose = -Z), brake / exhaust = bright red / bright texels of the lit lamp part (kind 4 /
  5); exports without a lamp part (MAP5 / MAP6 shared exports) take red texels on the tail
  faces (cross-checked: MAP5 fallback within 0.2 m of MAP1's lamp part for the same car); the
  search is limited to 2.2 m beyond the axles (MAP4's night cars carry 15 m painted beams).
- `UpdateLamps` every frame: world lamps (`IScene::Lamps()`), headlights on with the switch,
  brake lights 1 while braking, tail lights tailLevel (0.3) x switch.
- `BuildLocalLights`: cars ranked by their nearest lamp to the camera; the 5 nearest (the 5th
  fades as the 6th gets as close) get 2 headlights (2.6, 60 m, 30 / 12 degrees, warm white, RT
  shadows) + 1 red brake / tail spot (1.6, 9 m, 80 degrees, RT shadows) or car 6's exhaust;
  fixtures (`LampKind::Fixture`, lit signs, no shadow) take part per group; 16 lights max.
- Brake lights: lamp faces drawn as emissive draws (tint.w > 1: extra emission x
  emissiveGain 0.6 day / 2.0 night, tail lights fade in dithered), red cast on the road behind,
  glow sprites with halo (overlay, additive, depth-occluded at the lamp centre; wider in fog /
  rain), streaks on wet ground, red haze in fog (LampScatter).
- Overlay (after DLSS): rain streaks (alpha, soft against depth, lit by the lamps), lamp glows
  (additive), spray behind the cars on a wet road (old SmokeParticles), HUD last. Separate from
  feat/effects' systems.

### Track skies and sky runs (src/EnvironmentTools.*)

| track | sky | why |
|-------|-----|-----|
| MAP1, MAP3 | plain defaults (noon, frozen, clear) | other branches' checks run here |
| MAP2 | noon, dynamic weather (starts clear, first change after 2-6 min) | alpine weather |
| MAP4 | night run from 22:30 (1 h of sky in 4 min), moon phase 0.47 | night city, moon and stars |
| MAP5 | sunset run, heading -135 (sunset azimuth 87) | sunset over the sea side |
| MAP6 | sunrise run, heading -145 (sunrise azimuth 288) | sunrise over the open desert |

- Sky runs (`--sky-run`, `--run-minutes`, default 4): sunrise (from 30 min before, 75 min of
  sky), sunset (from 45 min before, 75 min), dawn-to-dusk, dusk-to-night (3 h), night (from
  22:30, 1 h). The day cycle is set so the run covers its span (MAP5 / MAP6: 76.8 min per 24 h,
  about 19 sky-minutes per real minute). Given `--time-of-day` / `--day-cycle` win.
- `--track-sky off`: the plain default on every track (noon, frozen, clear, heading 0).
- Headings chosen with the horizon scan of `--env-dump` (see CPU checks); latitude 45 kept.

### Wet driving

- One value: the Environment's wetness (0 dry; rain wets over ~20 s time constant, dries over
  ~90 s). `ScreamerScene::SetWetness(wetness, look.wetGrip)` each frame (EnvironmentFrame /
  --sim-only); `GripScale()` = 1 - wetness x (1 - wetGrip), wetGrip 0.75. The same value reaches
  the reflections (g_wetness) and the overlay spray.
- AI (main's racing-line model, `ScreamerScene::Step`): corner speeds from grip x mu (~sqrt(mu)),
  look-ahead / sqrt(mu) (earlier braking), braking deceleration 22 x mu, traction x(1 - 0.15
  wet), slip threshold (0.6 - 0.2 wet) x grip x mu with gain x(1 + 0.5 wet), drift cap
  0.35 + 0.05 wet rad, slower recovery, a small wander at speed on water, wheelspin up to a
  higher speed, following gaps x(1 + 0.5 wet). All factors are exactly 1 when dry.
- Arcade and stable: cars stay on their racing lines (lateral clamp +-2.5 m as before); the base
  model has no walls or collisions (feat/physics adds them), so wall hits cannot occur here.

### Register map

| register | owner | binding |
|----------|-------|---------|
| b0 | FrameCB (shared; this branch appends, rt-reflections' row kept) | root CBV 0 |
| b1 | ObjectCB root constants (rt-reflections: visible to all stages) | root 1 |
| b2 | LightCB, this branch (16 lights) | root CBV 6, pixel |
| b3 / t7 | feat/damage (appended dynamically after the 7 params: 7, 8) | |
| b4, t8-t12, u0-u1, s2 | feat/vegetation (own root signatures) | |
| t0 atlas, t1 TLAS, t2 indices, t3 vertices, t4 HD atlas, t5 HD rects, s0 | base | |
| t6, s1 | feat/content-pipeline | table 2 range |
Overlay root signature: unchanged (b0 OverlayCB, t0 depth, t1 atlas, t2 font, s0); the rain and
glow PSOs reuse it. No clashes.

## Steps

1. [x] Baseline: pre-crash state compiled and committed (65ace12). Screenshots deferred.
2. [x] Environment model + FrameConstants + sky / fog / lighting blend; noon identity.
3. [x] Car lamps: positions, light list (b2), RT-shadowed spots, emissive and glows, brake lights.
4. [x] Weather: fog, rain streaks, wet look with sky visibility, clouds, wind, dynamic weather.
5. [x] Keys / options, README.
6. [ ] Verification screenshots, videos, frame times (deferred: no GPU in this run).
7. [x] User requests 05:55-06:10: sky bodies, analytic sky, track skies, dynamic weather.
8. [x] Coast-to-coast at night: Environment API (sky runs, fixtures, skyline refresh), recipe.
9. [x] Wet driving with headless numbers.

## CPU checks (all passing)

Outputs under `work\agent_lighting\` (not committed). Scripts there: `run_checks.py env|sim ...`
(dumps and sim runs), `wet_driving.py` (driving table), `imgdiff.py` (rendering turn),
`merge\apply_recipe_rt_reflections.py`.

`--env-dump` on MAP1..MAP6 and the test scene (`envdump\*_env_log.txt`, CSVs; plots in
`plots\`): every check passes:
- noon / clear identity: sun vector, fog colour and density bit-identical to the old renderer;
  blend 0; sky tint exactly 1; no glow, stars, moon, sky fog, analytic sky, sun disc,
  directional fog; dry; no lights cast; true sun = original sun; with lampDay=0 no glow /
  emissive boost; no local light for a braking car at noon.
- weather: clear / cloudy / overcast / fog never wet the road in 60 s; rain wets (0.94 after
  60 s), fog dries it; a full sequence settles to exactly 0 again.
- curves: blend and fog colour continuous, headlights on at 23:00 in every weather, on at noon
  in rain / fog only, fog density > 10 x clear, overcast noon lit model; stars at 23:00 (clear
  1.0, cloudy 0.6, overcast / rain 0), none at noon.
- sky: sun at -0.833 degrees at sunrise and sunset; stars turn 15.041 degrees per hour; a full
  moon is fully lit (1.000) and rises 0.20-0.25 h from sunset.
- dynamic weather (2 h race from dawn, one sky day per hour): 43 changes, wet only after rain,
  largest step per 0.1 s rain 0.0025, wetness 0.0013; over 400 sky days fog 04-08 h is 5.8 x as
  frequent as 11-15 h, rain 14-18 h 1.41 x 00-04 h.

MAP1 (45 N, heading 0), selected rows of `envdump\MAP1_env.csv`:

| weather | hour | sun elev | moon elev | blend | stars | moon disc | sky model | fog density | wet | headlights | lamp light |
|---|---|---|---|---|---|---|---|---|---|---|---|
| clear | 12 | 33.5 | -28.7 | 0.00 | 0.00 | 0.00 | 0.00 | 0.0008 | 0 | 0.00 | 0.00 |
| clear | 16 | 11.8 | 5.7 | 0.11 | 0.00 | 1.00 | 0.96 | 0.0008 | 0 | 0.00 | 0.00 |
| clear | 17 | 2.2 | 15.9 | 0.67 | 0.00 | 1.00 | 1.00 | 0.0008 | 0 | 0.86 | 0.40 |
| clear | 17.5 | -2.9 | 21.1 | 0.96 | 0.00 | 1.00 | 1.00 | 0.0008 | 0 | 1.00 | 0.81 |
| clear | 18 | -8.1 | 26.1 | 1.00 | 0.42 | 1.00 | 1.00 | 0.0008 | 0 | 1.00 | 1.00 |
| clear | 23 | -54.2 | 54.6 | 1.00 | 1.00 | 1.00 | 1.00 | 0.0008 | 0 | 1.00 | 1.00 |
| cloudy | 23 | -54.2 | 54.6 | 1.00 | 0.60 | 0.64 | 1.00 | 0.0008 | 0 | 1.00 | 1.00 |
| overcast | 12 | 33.5 | -28.7 | 1.00 | 0.00 | 0.00 | 0.00 | 0.0008 | 0 | 0.00 | 0.09 |
| rain | 23 | -54.2 | 54.6 | 1.00 | 0.00 | 0.10 | 1.00 | 0.0028 | 1 | 1.00 | 1.00 |
| fog | 6.5 | -2.9 | -19.3 | 0.96 | 0.00 | 0.00 | 1.00 | 0.0168 | 0 | 1.00 | 0.81 |

Plots (`work\agent_lighting\plots\`), per track MAP1..MAP6 and test: `_curves` (sun, blend,
ground light, lamp light, fog density, wind), `_strips` (sky, fog, asphalt colours over 24 h per
weather), `_transition` (wetting / drying), `_sky` (sun / moon elevation, stars / moon / analytic
sky / sun disc visibility), `_moon` (lit fraction, rise / set over a month), `_dynamic` (2 h
dynamic race with wetness and states), `_horizon` (sun at 10 degrees visible by azimuth, sunrise
/ sunset marks). Panorama skyline masks: `envdump\MAPn_env_sky.png`.

Horizon scan (sun at 10 degrees visible somewhere / score "ahead", heading 0 vs chosen): MAP1 0
-> 20 (best -70 / 140; not used), MAP2 5 / 12, MAP3 2 / 0 (best 12), MAP4 0, MAP5 sunset 3 ->
15 at heading -135, MAP6 sunrise 6 -> 15 at heading -145. Median horizon 15-30 degrees on all
tracks: scenery, trees and (MAP5) bridge cables fill the 4 m height cells; the scan is a
heuristic to rank directions, the sun is seen through gaps; confirm on screen.

`--sim-only` lighting checks (`sim\*.txt`), every check passes: MAP1 noon (0 lights), MAP1 night
chase (mean 14.9 lights), MAP1 rain static, fog dusk orbit, day cycle from 17:00, MAP2 dynamic
(600 s), MAP3 rain night storm, MAP4 night, MAP5 sunset run, MAP6 sunrise run, MAP5 / MAP6
night, test scene. Checked every frame: <= 16 lights, <= 2 heads + 1 rear per car, exactly the
5 cars whose nearest lamp is nearest the camera, headlights 0.5..4 m ahead of the car pose
(racing line + slip + bank, independent of the draw matrices) and facing forward, rear lamps
behind facing back, left / right symmetric within 0.3 m, the nearest car's headlights and
brake light present when on.

Wet driving (`work\agent_lighting\drive\`, `--sim-only 600`, `--track-sky off`, noon, dry =
`--weather clear`, wet = `--weather rain` fully wet):

| track | lap dry s | lap wet s | slower | slip mean dry/wet deg | slip max dry/wet deg | brake dist dry/wet m | decel dry/wet m/s2 | gap mean dry/wet m | gap min dry/wet m | nose swing max dry/wet m |
|---|---|---|---|---|---|---|---|---|---|---|
| MAP1 | 39.27 | 44.00 | +12.0 % | 2.63 / 5.84 | 17.6 / 23.3 | 50.6 / 54.7 | 12.1 / 10.5 | 24.2 / 19.2 | 1.38 / 1.06 | 3.11 / 3.49 |
| MAP2 | 63.07 | 70.28 | +11.4 % | 3.52 / 7.64 | 17.3 / 23.4 | 44.9 / 53.1 | 11.7 / 9.4 | 25.2 / 26.8 | 2.19 / 0.53 | 3.19 / 3.42 |
| MAP3 | 74.36 | 84.24 | +13.3 % | 3.61 / 7.14 | 19.0 / 23.3 | 39.5 / 42.1 | 11.8 / 9.6 | 14.1 / 23.6 | 0.68 / 0.74 | 3.03 / 3.39 |
| MAP4 | 72.61 | 82.20 | +13.2 % | 3.27 / 7.17 | 17.8 / 23.1 | 41.5 / 43.3 | 11.4 / 9.5 | 22.6 / 24.7 | 0.76 / 0.67 | 3.09 / 3.44 |
| MAP5 | 141.69 | 157.97 | +11.5 % | 3.44 / 7.01 | 18.1 / 23.3 | 53.0 / 57.5 | 11.4 / 10.2 | 23.1 / 28.0 | 1.15 / 1.60 | 3.19 / 3.48 |
| MAP6 | 94.17 | 105.27 | +11.8 % | 3.12 / 6.52 | 18.6 / 23.3 | 40.3 / 43.8 | 11.5 / 10.0 | 23.3 / 25.3 | 0.60 / 1.85 | 3.19 / 3.50 |

- Laps 11.4-13.3 % slower (mean of the complete flying laps of all 10 cars). The first try with
  grip 0.70, traction -30 % and look-ahead / mu gave 17-21 %; tuned to grip 0.75 (the top of
  the requested 0.65-0.75), traction -15 %, look-ahead / sqrt(mu).
- Slip about doubles (mean 3 -> 6-7.6 degrees, max 18 -> 23 degrees); braking zones 3-18 %
  longer at 9.4-10.5 instead of 11.4-12.1 m/s2 mean deceleration.
- Lateral offset stays within the +-2.5 m clamp; the nose swings out 0.2-0.4 m more (3.5 m max).
  Wall hits: none possible (no collision model on this base). Off road: the car centres stay on
  their racing lines.
- Gap ahead (centre distance to the nearest car in front within 60 m): the mean grows on 5 of 6
  tracks (MAP1 shrinks: the slower pack bunches); minimum gaps are below a car width already
  when dry (the base AI overlaps cars; feat/physics fixes it), so they say little.
- Rain from 60 s on MAP1 (`--weather-change 60:rain`): grip changes by at most 0.00014 per frame
  (wetness ramps over ~20 s), largest deceleration 22.0 and acceleration 12.5 m/s2 (the dry
  limits: no jumps), all lamp checks pass.

## Merge notes

Files changed vs dff00fe: `build.bat`, `shaders/Scene.hlsl`, `shaders/Overlay.hlsl`,
`src/Overlay.*`, `src/Renderer.*`, `src/Scene.h`, `src/ScreamerScene.*`, `src/main.cpp`,
`README.md`; new `src/Environment.*`, `src/EnvironmentTools.*`, `src/WeatherFx.*`,
`tools/plot_environment.py`, this plan. All hooks were placed on lines no other branch changes
(base-line ranges of every branch compared); main.cpp is 47 inserted lines.

### merge-tree results (06:30, branch heads at that time)

| branch | head | result | compile check of the merged tree |
|--------|------|--------|----------------------------------|
| main | babfadf | clean | builds |
| feat/rt-reflections | deb3508 | Scene.hlsl (FrameCB block), Renderer.cpp (FrameConstants) | builds with the recipe below (shaders all variants + C++) |
| feat/effects | 3775ed5 | clean | 1 error: `smoke` undeclared (main.cpp `smoke.tint = ...`) |
| feat/damage | 4c79497 | main.cpp (--sim-only block) | not built (conflict) |
| feat/content-pipeline | 649a88b | Renderer.cpp (`params[6]` -> `params[7]` next to their range lines) | not built |
| feat/multiplayer | 72bd9e5 | README (Layout list), main.cpp (--sim-only block) | not built |
| feat/original-hud | 1280a47 | clean | builds |
| feat/physics | 03d06d6 | ScreamerScene.cpp (racing manners), main.cpp (--crash-test lines, --sim-only block) | not built |
| feat/coast-to-coast | 9013190 | clean | builds |
| feat/vegetation | 90954df | clean | builds |
| feat/photoreal-textures, feat/props3d, feat/track-variants | 6f779bb, a629029, 6a2fef9 | clean | build |

### feat/rt-reflections: exact recipe (checked: the merged tree compiles)

1. Scene.hlsl FrameCB and Renderer.cpp FrameConstants: the shared row
   (`g_reflections, g_wetness, g_glass, g_reflectPad`) merges identically; the hunk is this
   branch's block vs nothing (Scene.hlsl) / `};` + `static_assert(... == 304)` (Renderer.cpp):
   keep this branch's block and `static_assert(sizeof(FrameConstants) == 1120)`.
2. Renderer::Render: their `fc.wetness = wetness;` runs first, the Environment block then sets
   `fc.wetness = env_.wetness` (one value, from the Environment). To keep `--wetness W` as a test
   override: `fc.wetness = std::max(wetness, env_.wetness);`.
3. Sky seen by rays: rename their `SkyColor` (identical in both) to `SkyPanorama` and add
   `float3 SkyColor(float3 dir) { return SkyEnvironment(SkyPanorama(dir), dir); }` right after
   it; in PSSky replace `o.color.rgb = SkyEnvironment(o.color.rgb, dir) + LampScatter(...)` by
   `o.color.rgb += LampScatter(...)`. TraceReflection, LightAlong and the glass then see the
   night sky, stars and moon.
4. TraceReflection: `float3 c = ReflectionHitColor(...) * EnvironmentLightAny();` (hits lit like
   the scene; no lamps on reflected surfaces).
5. ApplyReflection glint: `c += float3(1.0, 0.95, 0.85) * GlintLight() * glint * ...` (low sun
   orange, moon dim, clouds none).
6. Water film: `const float wet = rainWet * (1.0 - TerrainLike(base));` (rainWet = wetness x
   ground x sky visibility x puddles, 0 on plants). TerrainLike sees the undarkened texel: the
   wet darkening applies to `lit`, not `base`. This also fixes their tunnel note: covered road
   and its markings stay dry.
7. Order already right after the textual merge: ShadeEnvironment (inside the unlit block) ->
   their ground / glass / ApplyReflection -> ApplyFog -> LampBeams. WetSheen skips itself when
   g_reflections > 0.5.
8. Interactions to look at on screen: the film's lerp(lit, hit, k) weakens this branch's lamp
   streaks at grazing angles (if lamp reflections look weak in rain, add the streak term after
   ApplyReflection); glass interiors follow g_fogColor and darken at night by themselves
   (optional: x EnvironmentLightAny()); lamp shadows follow F7 (`lc.shadows = fc.rtShadows`), so
   with reflections on and shadows off the lamps are unshadowed.
Script that applies 1 and 3-6 to a merged Scene.hlsl (used for the compile check):
`work\agent_lighting\merge\apply_recipe_rt_reflections.py MERGED.hlsl OUT.hlsl`.

### Other branches

- feat/effects: delete `smoke.tint = lighting.ParticleTint();` (main.cpp; their system replaces
  SmokeParticles) and give their smoke / sparks the scene light: `lighting.ParticleTint()` (grey
  at night) or FrameCB `g_lightBlend` / `g_ambient`. Their flame replaces the lit exhaust frame
  (`hideThrusterLamps_`); this branch's exhaust light and glow then double their flame glow:
  skip `LampKind::Exhaust` in `BuildLampGlows` when their flames are on. Wet road: they should
  read the Environment's wetness (`lighting.params.wetness`, the same value as
  `ScreamerScene::Wetness()`) to switch tyre smoke to water spray and to drop rubber skid marks
  in the wet (a later effects round); this branch's spray (old SmokeParticles, overlay) can go
  then. The lamp glow sprites are this branch's own overlay list and additive PSO.
- feat/damage: main.cpp sim-only block: keep the env-dump block, then
  `if (opt.simOnly > 0.0) { const int code = SimOnlyLighting(...); if (screamer) screamer->FinishDamage(); return code; }`.
  Lamps follow the body matrix (dented bodies keep their lamps). Root params: theirs append
  dynamically after this branch's 7 (indices 7, 8).
- feat/physics: Options / parse hunks: take their `crashTest` lines (`simOnly` lines are
  identical). Sim-only block as for damage (SimOnlyLighting runs the same 1/60 s updates).
  Step: their `RacingManners()` replaces the following logic: apply the wet gap factor
  `(1 + 0.5 * wetness_)` to its follow distances; keep the other wet factors (grip x
  GripScale(), look-ahead / sqrt, brake x GripScale(), traction, slip lines). Contact friction in
  the wet: scale their tyre / wall friction by `GripScale()` (and car-car by ~0.9 when wet).
  `LampCarPose` (checks only) should use their chassis frame (pos / fwd / up) after the merge.
- feat/multiplayer: README Layout and the sim-only block (`if (race) return race->RunHeadless(...)`
  first, then SimOnlyLighting). The player's `IDrivingModel` needs the grip scale from the same
  wetness (`screamer->GripScale()`, or `lighting.params.wetness` with look.wetGrip) for its
  tyre grip / braking / traction; network peers must use the same weather seed and options
  (dynamic weather is deterministic from the race clock and `--weather-seed`). Player car lamps:
  UpdateLamps reads `CarState::braking` / `thrust`; external cars must set them.
- feat/content-pipeline: Renderer.cpp `D3D12_ROOT_PARAMETER params[7]` with their atlasRanges[2]
  lines above it. Their `PackShade` (pattern 7) lights pack materials with a fixed sun and
  ambient: at dusk / night multiply by `EnvironmentLight(n)` (or use g_sunColor / g_ambient when
  g_lightBlend > 0), and add `ShadeEnvironment`'s local lights. Pack cars: FindLamps reads the
  atlas only, so pack textures give the nose / tail fallback positions.
- feat/vegetation: both parse `--wind`; this branch's parser comes first and also takes a
  strength 0..1: delete their `--wind` parse line and `Options::wind`, and feed
  `renderer.wind = {lighting.params.windDir, lighting.params.windStrength,
  lighting.params.windGustiness}` every frame (their V key can set `lighting.env.wind` /
  `windForce`). Their Vegetation.hlsl redeclares FrameCB up to g_hdTextures: to darken trees and
  grass at night extend the prefix to this branch's block and apply `EnvironmentLight(n)` (and
  `LocalLights` for headlights on trees if wanted); stars / sky are untouched by them.
- feat/original-hud, main, photoreal-textures, props3d, track-variants: nothing to do. After the
  merge re-export the tracks (MAP5 / MAP6 shared exports have no lamp part).

### feat/coast-to-coast (also at night: "coast to coast anche di notte")

The branch is finished and was not edited. Integration:
1. One global Environment for the whole route (EnvironmentFrame in main.cpp, as for a track).
   The route's run: `--sky-run dawn-to-dusk|dusk-to-night|night --run-minutes M` with M = the
   expected route time; the clock follows the race clock across legs (it never resets at a
   seam). Suggested defaults for the course: dawn on the Pacific, dusk on the east coast =
   `dawn-to-dusk` with M = the route's par time; a night run = `night` (from 22:30, 1 h of sky)
   or `dusk-to-night`.
2. Per-leg base sky and fog: CourseScene already returns the cross-faded leg fog colour from
   `FogColor()` (and density) and uploads the blended panorama rows: the Environment's
   `Compute(scene)` reads them every frame, so time of day, weather, stars and moon compose on
   top (fog = leg fog x sky tint + glow, or the analytic sky towards the low sun; sky = blended
   panorama x analytic ratio). Call `lighting.RefreshSkyline(*scene)` when the blended sky rows
   change (CourseScene knows: after each 1/32 blend step), so the sky mask follows; CourseScene
   must expose the CPU copy of the blended panorama through `Atlas()` / `SkyRow()` (it builds it
   on the CPU) or a small hook.
3. Night-original legs (3-3 Neon Mesa, 5-2 Midnight City, built from MAP4): the rule already in
   the Environment: a leg whose fog colour is dark counts as painted at night (`trackNight` from
   the blended fog luma, so it cross-fades over the 300 m seam): lamps on, only 30 % of the lit
   model applied, no sunset glow, stars and moon kept. At night these legs fit naturally. In a
   daytime run they read as a night city under a day sky: a "local night" (like driving into a
   tunnel or a storm), cheap and consistent with their textures; headlights switch on at the
   seam. Alternative: the route builder avoids MAP4 legs in daytime runs (consistent sky, but
   the route depends on the time of day and those legs are lost by day). Recommended: keep the
   local-night rule (simplest, deterministic) and offer the avoidance as a route option later.
4. At night: headlights on all cars: add `const std::vector<CarLamp>* Lamps() const override {
   return cars_->Lamps(); }` to CourseScene (the cars live in slot 0; UpdateLamps covers all
   simulated cars, the light list takes the 5 nearest to the camera whatever leg they are on);
   pass `screamer = &s->Cars()` as today (lamp switch, wetness). Fork gantry boards lit: add
   `LampKind::Fixture` lamps to the list (2 per gantry, above the boards pointing at them, `car`
   = 1000 + fork index, `on` = 1): BuildLocalLights treats each gantry like a car in the nearest
   selection (16-light budget shared) and lights them at night (fixtureIntensity, fixtureRange;
   no shadow ray). HUD and route map: the overlay draws particles, rain, glows, then the HUD
   (RouteMap must draw in the HUD segment or after the glows), all after DLSS and unaffected by
   scene lighting: readable at night.
5. Wet driving on the course: `screamer->SetWetness(...)` is done by EnvironmentFrame for the
   cars scene as for a track.

## Deferred on-screen verification (rendering turn)

From the worktree root (`cd <worktrees>/lighting-weather`), release
build (`build.bat`), one engine at a time:

```
set E=build\release\bin\OpenScreamerRTX.exe
set B=work\agent_lighting\base_dff00fe\bin\OpenScreamerRTX.exe
set S=work\agent_lighting\shots
set V=docs\videos
mkdir %S%
```
`%B%` is dff00fe built with the same dxc and flags (prebuilt in this run).

1. Noon identical to before (first check). No AA, paused, same frame:
   ```
   %B% --track work\MAP1.scrm --mode off --camera chase --time 12 --paused --frames 30 --no-hud --width 1920 --height 1080 --screenshot %S%\noon_base_chase.png
   %E% --track work\MAP1.scrm --mode off --camera chase --time 12 --paused --frames 30 --no-hud --width 1920 --height 1080 --look lampDay=0 --screenshot %S%\noon_branch_chase.png
   C:\Python312\python.exe work\agent_lighting\imgdiff.py %S%\noon_base_chase.png %S%\noon_branch_chase.png %S%\noon_diff_chase.png
   ```
   Expect 0 differing pixels (also `--camera static --time 8`, `--camera orbit --time 2`). With
   the default lampDay=1: only braking cars' lamp faces and their glows differ (mask). If a few
   pixels differ elsewhere, compare the shader code paths (DXC reordering) before anything else.
   MAP4 / MAP5 / MAP6 have their own skies: compare them with `--track-sky off`.
2. Times: `%E% --track work\MAP1.scrm --time-of-day T --camera chase --time 20 --frames 60 --no-hud --width 1920 --height 1080 --screenshot %S%\tod_T.png`
   for T = 6.7 (sunrise), 16, 17.0 (low sun: disc, warm clouds), 17.6 (purple belt opposite the
   sun), 18.2 (dusk, first stars), 23 (night: moon disc with phase and halo, stars, Milky Way,
   moon shadows; headlight pools with RT shadows; tail lights dim red). Look for: painted clouds
   kept and tinted, skyline silhouettes dark, no seam between fog and sky, no flicker.
3. Night sky: `--time-of-day 23 --camera orbit --moon-phase 0.25` (half moon lit on the sun's
   side) and `0.5`; MAP4 default (night run).
4. Weather: `--weather rain` at 12 and 23 (streaks, wet darker road in patches, lamp streaks on
   the road, spray), `--weather fog` at 12 and 21 (beams in the fog, halos), `--weather
   overcast` and `cloudy` at 12 and 17, `--weather rain --look skyRay=0` vs default at
   `--camera chase --time 15.5` (MAP1 tunnel: stays dry with the sky ray, wet without).
   With feat/rt-reflections merged: the same with F9 on / off (film vs placeholder sheen).
5. Brake lights: `--time-of-day 23 --camera chase --time 15` and `--weather fog --time-of-day 23`
   (red cast on the road behind, bright faces, halos, red haze in fog).
6. Sunrise / sunset tracks: MAP6 default (`--time 0`, the sunrise run), MAP5 default (sunset
   over the sea). If the sun sits behind scenery, sweep `--sky-heading` (MAP5 -170..-100, MAP6
   -180..-110) and update kMap5Heading / kMap6Heading.
7. Dynamic weather: `%E% --track work\MAP2.scrm --weather dynamic --weather-seed 3 --seconds 300`
   and `--weather clear --weather-change 30:rain` (wetness rising, cars sliding more, no jumps).
8. Frame time, 3840x1600 DLAA fullscreen, paused, 20 s each: `--fullscreen --mode dlaa --paused
   --seconds 20 --no-vsync` at noon, at 23:00 clear, at 23:00 fog (worst case: 15-16 lights, RT
   lamp shadows, beams), 23:00 rain (sky ray + streaks); split the costs with `--look
   scatter=0`, `--look skyRay=0`, `--look shadowMin=100` (no lamp shadows). GPU timestamps as
   feat/rt-reflections did (tools/gpu_timing.patch there) if CPU times are noisy.
9. Videos (15 s: `--frames 900 --record <file>.mp4 --width 1920 --height 1080 --no-hud`), to
   `%V%\<YYYYMMDD_HHMM>_lighting-weather_<what>.mp4`:
   - night_headlights: MAP1 `--time-of-day 23 --camera chase --time 5`;
   - rain: MAP1 `--weather rain --time-of-day 19.5 --camera chase --time 5`;
   - fog: MAP1 `--weather fog --time-of-day 21 --camera chase --time 5`;
   - day_cycle_timelapse: MAP1 `--time-of-day 16.5 --day-cycle 0.75 --camera chase --time 5`
     (8 sky-hours in 15 s);
   - sunrise_timelapse: MAP6 `--sky-run sunrise --run-minutes 0.25 --camera chase --time 5`;
   - sunset_over_sea: MAP5 `--sky-run sunset --run-minutes 0.5 --camera chase --time 5`;
   - night_sky: MAP4 default `--camera orbit --time 5` (moon and stars);
   - dynamic_weather_race: MAP2 `--weather dynamic --look weatherHold=0.08,dynamicFade=4
     --camera chase --time 5` (a state every ~15 s so changes fit in 15 s; also a real-pace run
     `--weather clear --weather-change 3:rain` showing the road getting wet).
   Extract frames at 2, 7.5, 13 s and check.

## Known issues / limits

- Nothing seen on screen yet: all looks are CPU-checked values; expect tuning (headIntensity,
  lampFalloff, nightAmbient, moonLight, scatter, streakGain, wetDarken, wetSheen, glowDay,
  emissiveDay / Night, fogDensity, overcastLight, sunDiscGain, moonGain, starDensity) with
  `--look` without rebuilding.
- Noon identity needs `--look lampDay=0` for braking cars (by design the brake lamps glow a
  little by day), and heading 0 (MAP5 / MAP6 have a sky heading: `--track-sky off`).
- Default changed from the pre-crash plan's 13:00 + 72 min cycle to noon frozen, so the
  default run equals the original everywhere except the track skies (MAP2, MAP4, MAP5, MAP6 by
  default: other branches' checks there should add `--track-sky off`).
- Without RT: no sky-visibility ray (covered ground gets wet), no lamp or moon shadows.
- 16 lights: only the 5 nearest cars cast light; farther cars glow only.
- Lamps from texture analysis: plausible on all models (checks), not seen. MAP5 / MAP6 shared
  exports lack the lamp part: brake lights glow and cast light but their faces are not drawn
  lit until re-exported.
- Horizon scan is a heuristic (cells filled by thin structures, trees); headings to be
  confirmed on screen.
- The analytic sky is a cheap fit, not Preetham / Hosek coefficients; as a ratio over the
  painted sky its absolute colours come from the panorama.
- Reflection hits at night use an averaged lit model (no lamps on reflected surfaces).
- The interactive loop switches the lamps and the wetness one frame late (invisible).
- TestScene (not unlit) gets sun direction, sky and fog only, no lit model.
- Wet darkening applies to car roofs and bonnets too (no per-draw car flag).
- Wet driving: no collisions or walls on this base, so "no wall hits" is by construction; gap
  statistics are dominated by the base AI's overlapping cars.
- Lamp scatter and the sky ray are unmeasured (expected a few tenths of a ms at 4K at night).

## GPU turn (2026-11-29 15:40-18:00, integrated build)

Worktree `wt\lighting-tuning`, branch feat/lighting-tuning from integration 987f1cd; data from
`work\agent_integration\exports` (round-4 re-exports) and `course_r4\legs`; scratch, logs, shots,
scripts under `work\agent_lighting_gpu\` (`run.ps1`: guard check + one engine run + log; `vid.ps1`:
15 s video + 3 frames; `imgdiff.py`, `sheet.py`; `build.cmd` at below-normal priority, `_CL_=/MP4`).
RTX 4070, 3840x1600 monitor. One engine at a time, vsync on except the short timing runs.

### Debug layer

- First run of the integrated build on a GPU: device removed after ~100 frames (0x887A0005 from
  EffectsRenderer's next allocation); the debug layer: `DrawIndexedInstanced: index buffer of
  1542504 bytes too small` (the vegetation's index buffer). Cause (cockpit merge): the car-glass
  overlays are drawn after the trees, grass and skid marks, which leave their own vertex / index
  buffers, root signature (skid marks) and topology bound; setting the scene root signature again
  in RenderVegetation also unbinds the damage records (t7). Fixed (1a808eb): the scene binding is
  one lambda, used again before the overlays.
- After the fix: `--debug-layer` 600 frames MAP1 night rain with `--damage-test` (orbit), 300
  frames each with `--no-rt`, fog at night, interior view in rain, the course LLLR night run (600
  frames); `--gbv` 300 frames night rain: no errors or corruption. Only warning: #1328
  CreateCommittedResource ignoring the UAV initial state of the BLAS / TLAS scratch buffers (185
  at load, harmless).
- b2 LightCB, sky ray, lamp shadows, overlay rain and glow PSOs: no messages. The new LightCB in
  the vegetation root signatures and the fog banks: checked with the same runs after the change.
- After the feedback round (effects root signature + b2, SRV slot 9 / t8 HD sky, LightCB pools and
  beams' look): --debug-layer MAP1 fog at night in a bank (300 frames), --gbv rain-fog at night
  (200 frames), the course (300 frames): again only the 185 / 26 load-time #1328 warnings.
- GPU guard: no HOLD during the whole turn (every run and the six Upscayl jobs checked it).

### Noon identity

Pre-lighting integration (9ec8cf2, after merge 12) against the lighting merge (63c74d0) built
from `git archive` (`work\agent_lighting_gpu\base_*`), the step-3 exports of that time, 1920x1080,
`--mode off --paused --frames 30 --no-hud`, lighting side `--look lampDay=0`:

| view | RT shadows + reflections | classic plants | differing pixels |
|---|---|---|---|
| chase 12 s | off | yes | 2 of 2,073,600 (max 1 level, two building edges) |
| chase 12 s | on | yes | 2 (the same two) |
| chase 5 s | on | yes | 0 |
| static 8 s | off | yes | 0 |
| orbit 2 s | off / on | yes | 0 / 0 |
| chase 12 s, depth view | on | yes | 0 |
| chase 12 s | off | realistic trees + grass | 111 (leaves only, max 88: the wind) |

- The lighting is neutral at noon: 0 pixels in five views; the two 1-level pixels at chase 12 s are
  geometry edges, the same with and without RT, and absent at 5 s (the race has run 12 s: last-bit
  differences in the camera path, not the shading).
- With the realistic vegetation 111 leaf pixels differ: merge 13 feeds the trees the
  Environment's wind (direction and gusts) instead of the VEG1 sway alone, so the leaves sit
  differently. Wanted (wind follows the weather); not a lighting change.
- This branch's later changes keep noon untouched by construction (all new terms are weighted by
  the lighting blend, lamp count, wetness or fog-bank count, all 0 at noon clear); `--env-dump`
  identity checks pass on MAP1, MAP4, MAP5, MAP6 (new: "no fog banks in clear weather").

### What the screen showed, and the tuning

| item | on screen (before) | change |
|---|---|---|
| night fog / rain | the whole view a bright tan veil, trees black against it | beams are low beams in the air too (little light above the cut-off), scatter 8 -> 4; trees and grass get the lamps and the beams (LightCB b2 in the vegetation root signatures) |
| clear night | faint white haze around the lamps | beams skipped below `scatterMin` 0.006 (clear air; saves 0.9 ms at 4K) |
| headlights | several cars' pools wash the road white (course start) | headIntensity 2.6 -> 2.2 |
| moon | unlit part of the disc black over the sky | the sky shows behind it, stars hidden; Milky Way fades in moonlight |
| interior at night | dashboard black, gauges unreadable | instrument light on the cockpit parts at dusk / night |
| MAP5 sunset | sun behind the city across the bay (heading -135) | heading -72: the sun sets on the open sea horizon seen from the bay (trackside camera ~110 s) |
| MAP6 sunrise | sun below the dunes and painted ridges for the whole run | run from 15 min before sunrise for 90 min: the sun clears the dunes at ~7.3 h |
| noon, cloudy, overcast, fog by day | as designed | none |

Looks per item (screenshots in `work\agent_lighting_gpu\shots`):
- Night: headlight pools with the low-beam cut-off (light on the road, not on the facades), RT
  shadows of the cars in other cars' beams (sharp wedges on the road), moonlight shadows on walls;
  stars, Milky Way (clearest without a moon), moon with maria, phase and halo (stronger in cloud).
- Brake lights: bright faces, red pool on the road behind, red streaks on the wet road, red haze
  in fog and in fog banks; tail lights dim at night.
- Rain: streaks, darker wet road, the RT film reflecting the lamps (only wet: dry road never
  reflects), spray and mist from the effects, cars sliding (slip max 22.9 deg in rain vs 17.6 dry
  on MAP1); the MAP1 tunnel stays dry (no film, no darkening under the roof).
- Fog: day visibility ~180 m, sky hidden in the matching grey; at night dark fog with the beams
  over the road; headlight halos.
- Tunnel fixtures (props3d): pools of warm light on the MAP1 tunnel road at night.
- 3D crowd at night: drawn and animated, dark (no stand lighting); a follow-up.
- Coast to coast at night (LLLR night run): headlights of the pack with RT shadows, stars; 5-2
  Midnight City as a local night at noon (lamps on after the seam). Fog banks are not laid on the
  course (no single racing line).
- MAP4 night: city sky, the picked moon and stars, moonlight shadows of the pillars.

Look values now (defaults changed this turn): scatter 4 (was 8), scatterMin 0.006 (new),
headIntensity 2.2 (2.6), moon picked (was phase 0.4), MAP5 heading -72 (-135), sunrise run
rise-0.25 h + 1.5 h (rise-0.5 h + 1.25 h); new: fogBanks 1, bankDensity 0.35, bankSpacing 700,
bankHeight 12, bankDrift 40, bankDriftSpeed 1, bankCaution 1, skyDetail 1, cityGlow 1,
windowLights 1, poolIntensity 1 (look list: 87 values).

### User requests of this turn

1. Moon of the night: none, 1/4, 1/2, 3/4 or full lit, picked from `--moon-seed` or the weather
   seed (seed 1 = 1/2, 2 = 1/4, 3 = full, 4 = 3/4, 5 = none; seeds 1-100: 14 / 20 / 27 / 20 / 19);
   the phase is the pick at the run's start and moves on day by day; `--moon-phase` overrides.
   A picked moon rides at least 120 degrees from the sun so every lit pick is in the night sky
   (23:00: 35 / 35 / 35 / 54 degrees up), lit from the sun's side at its phase. Moonlight and
   its RT shadows scale with the lit fraction (key light luma at 23:00: 0 / 0.029 / 0.058 /
   0.086 / 0.114); without a moon the night light and sky are x0.7 (x1.1 under a full moon) and
   every faint star shows (0 % washed out vs 60 %). MAP4 and the other track skies use the pick
   (MAP4 had a fixed 0.47: the user wants no default full moon). Checked by `--env-dump`
   (`*_moonpicks.csv`).
2. Fog banks: `src\FogBanks.h`, Environment::SetBankLine / Compute, FillFogBanks; Scene.hlsl /
   Vegetation.hlsl FogBankDepth (closed form, = numerical integral within 0.04 %). One per 700 m
   of racing line (MAP1 4), centre visibility 8-14 m, soft edges, exactly 0 outside, drifting
   +-40 m with the wind at 1 m/s and re-forming upwind (fading over the last / first 20 % of a
   drift), only with the fog (fog, rain-fog, dynamic). Lamps in a bank: their beams scatter in
   the bank's density (short bright haze), glow sprites widen and dim through it. AI: speed no
   higher than `FogVisibilitySpeed(3 / density)` (stop within the visibility + 30 m at 12 m/s2:
   ~110 km/h at 8 m), only where a bank is at the car or 25 / 50 m ahead; elsewhere untouched.
   `--sim-only` MAP1 240 s fog: 24.5 % of car-frames in a bank, 124 km/h there vs 171 km/h
   outside, lowest visibility at a car 9.1 m, laps 44.66 s (39.84 s with `bankCaution=0`);
   rain-fog: 127 vs 161 km/h; density exactly 0 outside every bank (checked every frame).
   Network: the layout and drift come from the weather seed and the race clock.
3. Rain and fog together: weather `rain-fog` (rain 0.8, fog 0.8, clouds 1, breezy), F11 cycles
   clear, cloudy, overcast, rain, fog, rain-fog, dynamic; in the dynamic chain from rain (0.12),
   fog (0.12) and overcast (0.05), likelier at dawn, back to rain / fog / overcast; noon visibility
   197 m; wet road; banks. Rain now thickens only the track's haze and fog adds its own density
   (rain alone and fog alone unchanged).

### User feedback on the first showcase (four points)

1. "le tracce nere si vedono nettamente nella nebbia": the effects' skid marks, tracks in the
   water film, smoke, spray, droplets and sparks were fogged with the weather's fog only, so in a
   fog bank they stayed black / crisp over a road the bank had hidden. Effects root signature +
   b2 (the scene's LightCB), Effects.hlsl `FogFactor` with the same closed-form bank depth;
   additive sparks dim by the transmittance; rain streaks fade with the bank density at the
   camera (WeatherFx). The lamp glows were already bank-aware (CPU). The re-recorded clip still
   showed dark lines at dusk: the scene pass adds the headlight beams' in-scattered light to the
   road pixel, and the alpha-blended mark darkened that light too (confirmed with
   `--no-effects`). Marks and water tracks now blend as rubber seen through the fog plus the same
   beams in front of them (`LampBeamsTo`, LightCB carries the beams' look): only the surface's
   light changes, which is exact. Smoke and droplets fade with the transmittance.
2. "il cielo di giorno ... poco dettagliato": the panorama was point sampled (each texel a 6 x 3
   px block at 1080p, 12 x 6 at 4K). `tools\sky_hd.py` upscales each track's sky x4 with Upscayl
   (digital-art-4x, the HD world's tool; wrap-padded 32 columns so the seam stays continuous,
   blended 15 % with bicubic) to `<track>_skyhd.png` (2048 x 1024; this turn's six in
   `work\agent_lighting_gpu\skyhd\`), loaded next to the track or with `--sky-hd FILE`, sampled
   at t8. Without one (coast-to-coast legs, packs): bicubic sampling + procedural cloud detail
   (6-octave fbm on a cloud layer in perspective, lit from the sun, faint cirrus). Colours,
   horizon and the painted skyline stay the track's. `--look skyDetail=0`: the painted texels as
   before (the noon identity now needs `skyDetail=0,lampDay=0`). `--env-dump` writes the clean
   `<dump>_panorama.png` the tool reads.
3. "di notte, nella città ci deve essere più luce": with the city lamps' switch (`cityLamps`:
   dusk on, always on painted-night tracks) the rooms behind the building glass light up (more
   of them, x1..4 brighter by room, curtains backlit, look `windowLights`); a warm city glow on
   the night sky, stronger under clouds and in haze, and in the night fog colour (per track:
   MAP1 / MAP4 1, MAP5 0.8, MAP3 0.5, MAP6 0.3, MAP2 0.25, others 0.6; look `cityGlow`). The
   light side for feat/street-lamps (geometry by that branch): the 4 nearest SCFX fixtures stay
   real lights, the next 24 within 160 m become unshadowed pools (LightCB pool arrays, road,
   trees and grass; look `poolIntensity`) so street lamps never take the cars' headlights;
   fixture range from the SCFX throw (floodlights reach); glow halos on fixtures at night;
   pattern-7 lens materials with flag bit 2 (0x4, together with the unlit bit 1) light with the
   switch (x1.6 at night, x0.18 dim glass by day).
4. "glitch con la nebbia" (fog videos reviewed frame by frame): unfogged black marks in banks
   (fixed, 1); banding of the dark fog / sky gradients in the 8-bit image (fixed: +-0.5 level
   dither in the blit at dusk, night, under clouds and in fog, never by clear day); the haze
   inside a bank showed the beam dither's diagonal pattern (3 equi-angular samples over a 60 m
   chord in a 0.2-0.35 / m medium): the integral now stops at 6 optical depths from the camera
   and takes 8 samples where the medium is denser than 0.03 / m (banks only); rain
   streaks crisp inside a bank (fixed); fog inside the MAP1 tunnel lit warm by its fixtures
   (kept: fog drifts in; a covered-camera reduction is a follow-up); bank edges and drift
   smooth (no popping: <= 16 banks, 8 nearest on the GPU, faded in / out over 20 % of a drift).

### Frame time (3840x1600 DLAA, fullscreen, MAP1 start grid paused at 5 s, 15 lights, `--no-vsync` 12 s)

| case | median ms | p99 ms |
|---|---|---|
| noon clear | 5.93 | 7.26 |
| 23:00 clear (15 lights) | 8.29 | 10.57 |
| 23:00 clear, no lamp shadow rays (`shadowMin=100`) | 6.91 | 8.86 |
| 23:00 clear, lights of one car only | 6.58 | 7.58 |
| 23:00 rain | 12.41 | 13.81 |
| 23:00 fog | 9.53 | 11.10 |
| 23:00 fog, no beams (`scatter=0`) | 8.33 | 10.44 |
| 23:00 fog in a bank (45 s) / banks off | 9.15 / 9.00 | 10.65 / 10.16 |

After the feedback round (same setup): MAP1 noon at 32 s (open view, HD sky) 10.53 ms = with the
painted texels 10.53 ms (the HD sky costs nothing measurable); 23:00 at the grid 8.13 ms with
the fixture pools, 7.87 without (0.26 ms); 23:00 fog inside a bank 10.39 ms (9.15 before the
8-sample dense beams and the marks' beams: +1.2 ms, only inside banks).

Before the beam threshold and the light early-out: 23:00 clear 9.19 ms, rain 12.56 ms. Splits:
lamp shadow rays 1.4 ms, beams in fog 1.2 ms, 15 lights' surface light 1.7 ms dry, fog banks
0.15 ms, sky-visibility ray in rain 0.20 ms, RT film 0.5 ms, effects in rain 0.36 ms, rain
streaks 0.21 ms; the wet lamp path (streaks of every light on every wet pixel) is the rest of
rain's +4.1 ms (with one car's lights rain costs 8.72 ms).

### Videos (15 s, 1920x1080, 60 fps; final build, HD skies; in docs\videos)

The first round (17:01-17:18) was replaced after the user's feedback; three frames of each clip
checked (`work\agent_lighting_gpu\frames`).

| clip | file | what |
|---|---|---|
| 60 s showcase | 20261129_1812_showcase_60s.mp4 | 5 x 12 s: MAP5 sunset over the sea, MAP1 night rain, MAP1 fog bank at dusk, MAP5 city at night, coast to coast at night (3600 frames; frames at 5, 20, 35, 50 s checked) |
| night race with headlights | 20261129_1743_lighting-weather_night_headlights.mp4 | MAP1 23:00, full moon |
| rain | 20261129_1805_lighting-weather_rain.mp4 | MAP1 21:00: film, red streaks, spray, cars sliding |
| fog | 20261129_1806_lighting-weather_fog.mp4 | MAP1 21:00: beams over the road, tunnel |
| fog bank | 20261129_1807_lighting-weather_fog_bank.mp4 | MAP1 dusk: into and out of a bank, red haze, AI slowing |
| rain and fog | 20261129_1808_lighting-weather_rain_and_fog.mp4 | MAP1 19:00 rain-fog |
| day-cycle time-lapse | 20261129_1748_lighting-weather_day_cycle_24h.mp4 | MAP1 04:30 -> 00:30 in 15 s |
| sunrise MAP6 | 20261129_1749_lighting-weather_sunrise_map6.mp4 | the sun clearing the dunes |
| sunset MAP5 | 20261129_1750_lighting-weather_sunset_over_sea_map5.mp4 | trackside, the sun on the open sea at ~6.6 s |
| night sky | 20261129_1750_lighting-weather_night_sky_moon_stars_map4.mp4 | MAP4 night run, full moon, stars |
| night city lights | 20261129_1751_lighting-weather_night_city_lights_map5.mp4 | MAP5 22:30 cloudy: lit windows, city glow |
| dynamic weather | 20261129_1809_lighting-weather_dynamic_weather_map2.mp4 | MAP2 seed 9: clear -> fog (bank) -> cloudy |
| coast to coast at night | 20261129_1753_lighting-weather_coast_to_coast_night.mp4 | LLLR night run |
| no moon vs full moon | 20261129_1818_lighting-weather_moon_none_vs_full.mp4 | MAP6 21:30, seeds 5 and 3 side by side |

### Known issues

- Crowd stands are dark at night (no floodlights); spectators are only lit by the moon / sky.
- Fog banks need a closed racing line: none on the coast-to-coast course; the effects' smoke,
  rain streaks and the reflection rays see the weather's fog, not the banks.
- Lamp light on surfaces inside a bank is not attenuated by the bank (the camera fog hides it).
- A picked crescent or half moon rides higher than a real one would at that hour (120 degrees
  from the sun), on purpose.
- Night rain costs 4 ms at 4K with 15 lights (wet streaks of every light per wet pixel).
- MAP5's sunset over the open sea is seen across the bay (trackside camera, or looking back);
  driving, the sunset sky is ahead on the start straight.
- Lit windows exist only on panes the glass pass marked (HD reflectivity >= 0.6: 44 materials on
  MAP1, 57 on MAP5, 11 on MAP2); painted windows in other textures stay dark at night. Street
  lamps and floodlights need feat/street-lamps' lights.bin (until then only MAP1 / MAP2 / MAP4 /
  MAP6 tunnel and gantry fixtures light pools); the crowd stands stay dim without floodlights.
- The HD skies are per track files; the course's blended panorama uses the procedural detail.
  Upscayl left a few thin bright strokes in MAP2's sky (from dithered texels).
- Fog inside tunnels is the weather's (lit by the fixtures), not reduced under a roof.

### Merge notes for integration

- Commits: 1a808eb (renderer: scene binding before the glass overlays: an integration bug of the
  cockpit merge, take it first), fee8f06 (tuning + moon + fog banks + rain-fog), 9f5b7dd (beam
  threshold, light early-out, cabin light weight), 66dcaa8 (user feedback: fogged effects, HD
  sky, city lights, dither), 99c73da (marks with the beams in front of them, dense-medium beam
  sampling), then the plan.
- Files: shaders/Scene.hlsl, shaders/Vegetation.hlsl, shaders/Effects.hlsl, shaders/Blit.hlsl,
  src/Environment.*, src/EnvironmentTools.*, src/FogBanks.h (new), src/Renderer.*,
  src/RendererDamage.cpp, src/RendererVegetation.cpp, src/EffectsRenderer.*, src/Scene.h,
  src/ScreamerScene.*, src/WeatherFx.cpp, src/Cockpit.cpp, src/main.cpp, tools/sky_hd.py (new).
- LightCB grew (fog banks, per-light medium): LocalLightConstants and both shader copies must
  stay identical (static_assert on the C++ side). The vegetation root signatures now have b2
  (trees param 10, grass param 4).
- Weather enum: RainFog = 5, Dynamic = 6 (was 5): anything storing the enum as a number (none
  found) must follow. Cockpit draws carry `extra.w = -1` (cabin light flag).
- `--camera-pitch DEG` added to main.cpp's options (ScreamerScene::cameraPitch_).
- Headless suites: `--env-dump` CSVs change (rain-fog rows, `_moonpicks`, `_banks`), the moon is
  picked (phase at the start), MAP5's heading, sunrise run span; `--sim-only` with fog now
  slows the AI in banks (laps +12 % on MAP1); every other weather's driving is unchanged.
- Feedback round (66dcaa8): the effects root signature has a 4th parameter (b2 = the scene's
  LightCB, `EffectsDrawContext::lightCb`); the scene SRV heap has 10 slots (9 = HD sky, t8, in
  the atlas table); `IScene::SkyHd`; FrameCB pads now carry values (`g_reflectPad` ->
  g_skyDetail, the cockpit's `wiperPad[0..1]` -> window lights / pool intensity, `miscLook.w` ->
  city lamps, `skyLook2.w` -> city glow): another branch must not reuse them as pads. LightCB grew
  again (pool arrays, then `scatter`: the beams' look for Effects.hlsl); Effects.hlsl,
  Vegetation.hlsl and Scene.hlsl declare it and carry copies of FogBankDepth / LampScatter (keep
  in step).
- HD skies: copy `work\agent_lighting_gpu\skyhd\MAPn_skyhd.png` next to the exports as
  `MAPn_skyhd.png` (or regenerate: `--env-dump X.csv` then `tools\sky_hd.py X_panorama.png
  MAPn_skyhd.png`, Upscayl on the GPU); without them the bicubic + procedural sky is used.
- What feat/street-lamps must match: lamp lights in the SCFX `<track>_lights.bin` (version 1,
  80-byte records: pos, dir = the spot axis pointing at the road, normal, axis, half size, rgba
  (ignored: warm white), group, throw = distance to the lit road in m: it sets the reach and the
  intensity). The engine takes the 4 nearest as shadowless real lights and the next 24 within
  160 m as pools; floodlights should aim `dir` at the stands / grid with their real throw (range
  1.6 x throw). Lens heads: pattern 7, texBase 0xFFFFFFFF, flags (texSize) = 0x2 | 0x4, vertex
  colour = the lit lens colour; glow halos come from the fixtures' positions (lens size = half
  size). Gantry boards of the course keep car ids 1000-1999 (no halo).

## Progress log

- 00:30 plan created; 00:56 machine crash (work uncommitted).
- 05:05 resumed; 05:11 pre-crash state checked, built, committed (65ace12).
- 05:41 ca8a34a: look parameters, overcast, wind, sky-visibility wetness, light list ranked by
  the nearest lamp, rear lamps from body texels, axle window (MAP4 beams), CPU checks.
- 05:45 b8a3999: twilight / moon light fixed after the plots; grey overcast sky; plots tool.
- 05:53 0543d2f: hooks moved off other branches' lines (EnvironmentFrame), --wind S.
- 05:55 3c4ac3f: helpers for feat/rt-reflections; merged rt-reflections tree compiled.
- 05:58 f26c6de: options member moved off feat/vegetation's new insertion point.
- 06:00 user requests (sky, track skies, dynamic weather), coast-to-coast at night, wet driving.
- 06:28 6e3cad7: sky geometry, analytic sky, stars, moon, dynamic weather, track skies, wet
  driving, CPU checks and plots. 06:30 1e4175f: wet factor off coast-to-coast's line.
- 06:35 merge-tree and compile checks, plan, README.
- 15:40-18:20 GPU turn on the integrated build (feat/lighting-tuning): device-removal fix (1a808eb),
  noon identity, presets tuned, moon picks / fog banks / rain-fog (fee8f06), perf (9f5b7dd), user
  feedback on the showcase: fogged effects, HD skies, city lights, dither (66dcaa8), marks with the
  beams, dense-medium sampling (99c73da); timings; 13 videos + the 60 s showcase.
