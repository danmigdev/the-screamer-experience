# Player-controlled car and multiplayer

Branch `feat/multiplayer` (worktree `wt/multiplayer`). Started 2026-11-29 00:27.

## Goal

1. A player-driven car (keyboard arrows/WASD, XInput gamepad) with an arcade driving model,
   staying on the road, laps / position / reset, camera and HUD following it (`--player`).
2. Basic car-to-car contact between the player and the AI cars.
3. UDP multiplayer (`--host [IP:]PORT`, `--join IP:PORT`), up to 7 players, the rest AI
   simulated by the host; host-authoritative race clock and AI, client-simulated own car,
   snapshot interpolation, join / leave / timeouts, synchronised countdown.
4. Scripted, non-interactive verification (autopilot / input script, headless runs, logs).

Coordination: branch `feat/physics` (finished, 03d06d6) owns collisions, car-car and
car-wall. The driving model here is deliberately simple and sits behind `IDrivingModel`
(inputs -> car pose and visual fields); the car-to-car contact here is a minimal placeholder
that physics' solver replaces at merge (see "Fit with feat/physics"). The network protocol
exchanges a generic transform + velocity + visual fields, independent of the model.

## Architecture

New files (self-contained):
- `src/Input.h/.cpp`: keyboard (foreground window only), XInput pad, `--input-script`,
  edge-triggered actions (reset, start). No window (headless) = no devices.
- `src/Road.h/.cpp`: `RoadModel` - the reference racing line (path 0) resampled at 1 m,
  projection (s, lateral d), road extents left / right estimated from the track triangles,
  XZ grid of the track triangles near the road for height queries.
- `src/PlayerCar.h/.cpp`: `IDrivingModel` and `ArcadeDrivingModel` (speed-dependent
  steering, grip / drift, slopes, road edges as soft walls), plus the autopilot.
- `src/Net.h/.cpp`: Winsock UDP socket, receive thread (arrival timestamps), the protocol,
  host / client session, interpolation buffers, clock sync, statistics, network simulation.
- `src/Race.h/.cpp`: `RaceSession` - glues scene, local player, remote cars, contact,
  countdown, chase camera, HUD information, `--sim-only` headless loop, `--trace`.
- `src/RaceHud.h/.cpp`: `RaceHudInfo` (the race's HUD information as plain data: banner,
  countdown, lobby counts, finish, players and pings, name-tag positions) and `DrawRaceHud`
  (its default drawing with the overlay font).
- `tools/net_test.py`: multi-process tests on 127.0.0.1 and their analysis.
- `tests/wall_reset.txt`: input script of the wall / reset test.

Hooks in existing files (small and additive):
- `ScreamerScene.h`: `CarState::external` + `rot` (chassis quaternion), `onStep` /
  `onReset` callbacks, `friend class RaceSession`.
- `ScreamerScene.cpp`: `Step()` skips external cars; `Update()` calls `onStep` after each
  fixed step and takes an external car's chassis from its pose (stores `rot` for the AI, for
  the network); `ResetSimulation()` keeps the external flag and calls `onReset`; the smoke
  emitter velocity uses the chassis forward axis.
- `main.cpp`: `RaceOptions` parsing (`ParseRaceArg`, `RaceUsage`), `RaceSession` creation,
  `--sim-only S` (same name and behaviour as feat/physics; with a race it runs
  `RaceSession::RunHeadless`), per-frame `Advance` / `AfterSceneUpdate` / `BuildHud`.
- `build.bat`: `ws2_32.lib xinput.lib`.
- `Renderer.cpp`: screenshot readback range fix (the last row is not padded; widths whose
  rows are not 256-byte multiples, e.g. 800, failed to map).
- `README.md`: a "Player and multiplayer" section and layout entries.

External cars keep `CarState::s = progress (laps) * path length` and `v`, so the scene's
telemetry, lap logging and ranking work unchanged for them.

## Protocol (UDP, little endian, version 1)

Every packet starts with `Header { u32 magic 'ORTX', u8 version, u8 type, u16 seq }` (8 B).

| type | dir | body |
|------|-----|------|
| 1 HELLO    | C->H | u32 nonce, u32 trackHash |
| 2 WELCOME  | H->C | u32 nonce, u8 slot, u8 maxPlayers, u8 carCount, u8 laps, u32 trackHash |
| 3 REJECT   | H->C | u32 nonce, u8 reason (1 full, 2 track mismatch) |
| 4 STATE    | C->H | u8 slot, u8 pad, u16 rttMs, u32 sendTimeMs, CarRecord |
| 5 SNAPSHOT | H->C | u8 phase, u8 carCount, u16 humanMask, f32 raceTime, u32 echoTimeMs, u16 echoHoldMs, u16 pad, u16 pingMs[8], CarRecord x carCount |
| 6 BYE      | both | u8 slot |

`CarRecord` (42 bytes): f32 t (race time the state is valid at), f32 pos[3], i16 quat[4]
(/32767), i16 vel[3] (cm/s), i16 speed (cm/s, signed), i8 steer, slip, roll, pitch
(rad x 100), u8 flags (braking, thrust, human, finished, airborne), u8 slot,
f32 progress (laps, for ranking).

Rates: STATE 60 Hz, SNAPSHOT 30 Hz (all cars). Sizes: STATE 58 B, SNAPSHOT 40 + 42 x 10 =
460 B (measured: client tx 3.4 KB/s, rx 13.5 KB/s). Timeout 5 s. HELLO resent every 0.5 s.
Phases: 0 lobby (clock frozen at -countdown), 1 countdown (-3..0 s), 2 race.
Clock: RTT = arrival - echoed send time - host hold time; client offset = raceTime + rtt/2 -
arrival, smoothed (5% per snapshot, re-snapped beyond 0.25 s). Packets are time-stamped on
arrival by a receive thread (not when the frame loop polls them).
Interpolation: remote cars are shown `delay` in the past, interpolated between states,
extrapolated up to 150 ms past the newest (300 ms back before the oldest: a car just taken
over keeps moving). `delay` = 100 ms, raised per car (up to 300 ms) when its states arrive
older (latency, relay through the host, loss): the largest age a car's newest state reached
before the next came, decaying 20 ms/s; outages of 0.25 s and more are ignored.
Join during a race: the client takes over the AI car of its slot (position, speed, laps;
that lap is not timed). Leave (BYE) or timeout: the host hands the car back to the AI.

## Fit with feat/physics

feat/physics (03d06d6) owns collisions; its plan says external cars keep their pose and the
contact response goes to the external driver. How the two fit at merge:

- `IDrivingModel` stays the player car's model (physics was rescoped to collisions only).
  Its contact entry point already has physics' response shape:
  `ApplyContact(push, dVel, dYawRate)` (world space).
- Delete `RaceSession::Contacts()` (two circles per car, player vs AI / remote players) and
  let physics' contact pass handle every car:
  - `ScreamerScene::Advance(dt)`: call `onStep(dt)` first (the player's driver steps, its pose
    is written to `CarState`), then the substeps. `PlaceCar(k)` and the AI step skip
    `c.external` cars. RaceSession must also set `c.up` (from `rot`) for physics'
    chassis matrix, and should give physics the driver's velocity (`DriveState::vel`) for
    the `CarBody` of an external car, since an external car moves once per 120 Hz step,
    not per substep.
  - `ApplyContactResponse(k, body)` for an external car: if it is the local player, add the
    push to `c.pos` and hand `push / dVel / dYawRate` to the driver through a new callback
    (e.g. `onExternalContact(k, push, dVel, dYawRate)` -> `driver_->ApplyContact`); if it is
    a remote network car, drop it (its owner resolves its own half on its machine). The AI
    side of a contact with a player is resolved by physics as usual (on the host).
  - Walls: the arcade model keeps the road extents as soft walls (backstop); physics' car-wall
    contacts (barriers, objects) come on top through the same callback. Re-run
    `tests/wall_reset.txt` after the merge.
- `src/Contacts.h` is not used here (not copied). Physics' `Contacts()` events will include
  the player and network cars, so effects and damage get them without changes.
- No contact messages on the network: each machine resolves contacts of its own car; the
  others see the result through its states.

## Steps

1. [x] Hooks in ScreamerScene, main options, build libs.
2. [x] Road model (projection, widths, heights), arcade driving model, input, autopilot.
3. [x] Race session: countdown, laps, reset, camera, HUD extras (as data), contact with AI.
4. [x] Networking: host / client, interpolation, clock sync, join / leave / timeouts, stats.
5. [x] Headless verification: scripted laps, wall / reset test, host + 1 / + 2 clients,
   packet loss and latency. On-screen checks deferred (below).

## Results (headless, no GPU)

All with the build of 44b9b58 (except where noted), `--sim-only` (no window, no D3D12
device), logs under `work\agent_multiplayer\`. Networked runs are separate processes on
127.0.0.1 started by `tools\net_test.py` (logs, traces and `report.md` in `net_pair\`,
`net_three\`, `net_lossy\`).

Scripted player laps (`--autopilot --sim-only 330`, the autopilot drives through the same
inputs as a player; `sp_autopilot_mapN.log`), deterministic (same times on every run):

| Map  | Player laps (s)          | AI laps, feat/physics plan (s) | Wall hits | Resets |
|------|--------------------------|--------------------------------|-----------|--------|
| MAP1 | 40.44 / 37.93 / 37.51    | 43.07 / 40.12 / 40.13          | 0         | 0      |
| MAP2 | 62.72 / 59.54 / 60.49    | 68.22 / 65.47                  | 0         | 0      |
| MAP3 | 69.75 / 67.08 / 67.08    | 79.65 / 77.65                  | 0         | 0      |
| MAP4 | 70.50 / 67.39 / 67.39    | 79.08                          | 0         | 0      |
| MAP5 | 135.26 / 131.53          | 149.83                         | 0         | 0      |
| MAP6 | 88.71 / 86.03 / 86.03    | 99.92                          | 0         | 0      |

150 s of MAP1 simulate in 0.66 s. The road model builds in 43-66 ms.

Wall / reset (`--input-script tests\wall_reset.txt --sim-only 30`, `wall_reset_map1.log`): left
edge at 2.93 s (122 -> 105 km/h), scraping along it (10 hits), reset at 9.02 s (lateral
-5.2 -> -4.5 m, back on the road facing along it), right edge at 13.83 s (150 -> 39 km/h),
reset at 17.02 s, one more hit, reverse while the brake is held. 13 wall hits, 2 resets, the
car's centre never closer than 1.00 m to a road edge (the body is kept inside), on the road
at the end.

Network, host + 1 client (`net_pair`, 2 x ~58 s): joined after 7 ms; the countdown started
when 2 players were in; race clocks crossed zero 0.30 ms apart; client clock vs host clock
+0.24 ms mean (std 0.03, max 0.35 ms) over 3300 frames; RTT 0.5 ms. Remote cars shown vs
where their owner had them 100 ms earlier: median 1.1-1.2 cm, p95 1.6 cm, max 7 cm, every
car, both directions (the delay itself is ~5 m at racing speed). A third client with MAP2 was
refused ("different track", exit code 3). Client leaving: "left (goodbye)" on the host.
Traffic per client: tx 60 pkt/s 3.4 KB/s, rx 30 pkt/s 13.5 KB/s.

Network, host + 2 clients with timeout and rejoin (`net_three`, build before the timeout log
change): both clients joined (6 and 15 ms), countdown started with 3 players; zero
crossings -0.30 / -0.20 ms vs the host; clocks +0.26 / +0.11 ms mean (max 0.32 ms).
Client 2 quit without a goodbye at race time 29 s: the host gave its car back to the AI
5.01 s after its last frame ("timed out"). A new process joined at race time 40.5 s, got the
same slot and took over the AI car where it was (1602 m, 221 km/h, lap 1 at 0.83 laps); the
host showed it as a player car again 8 ms later; its clock zero crossing matched the host's
to 0.0 ms. Positions: median 0.4-1.3 cm, p95 <= 1.7 cm, max 27 cm (one AI car, one frame, in the
rejoined client's view), no frame above 1 m. The interpolation delay stayed at 100 ms throughout.

Network with loss and latency (`net_lossy`, `--net-sim 5,40` in all three processes: 5% loss
on send, 40 ms on receive, so 40 ms one way, 80 ms round trip): RTT measured 80.2 ms; zero
crossings -0.10 / +0.50 ms; clocks +0.14 / +0.11 ms mean (max 0.52 ms); the interpolation
delay adapted per car: 122-127 ms for the host's car and the AI on the clients, 171-179 ms
for the other client's car (relayed through the host: 40 + 33 + 40 ms), 101 ms on the host.
Positions: median 2-7 mm, p95 <= 1.2 cm, max 18 cm, no frame above 1 m.

## Deferred on-screen verification

Already seen (pre-crash renders, 800x450, viewed as files in this run): chase camera behind
the player's car, the HUD (lap, position, speed, gear, map) following it, the FINISHED banner
("POSITION 2  TIME 1:55.87"); the rendered 3-lap autopilot run gave the same lap times as the
headless one (40.44 / 37.93 / 37.51 s), so `--sim-only` reproduces the rendered simulation.
Never seen: the countdown / GO banners, the controls hint, the lobby, players bar and name
tags, two windows, keyboard / pad driving.

Nothing below has been run in this session (GPU rule). Run from the worktree root
(`<worktrees>/multiplayer`) with `build\release\bin\OpenScreamerRTX.exe`
(abbreviated `ORTX` below); screenshots go to `work\agent_multiplayer\`.

1. Player car, chase camera and HUD (single player, the autopilot drives through the same
   inputs as a player):
   ```
   ORTX --track work\MAP1.scrm --player --frames 60 --screenshot work\agent_multiplayer\screen_hint.png
   ORTX --track work\MAP1.scrm --autopilot --frames 100 --screenshot work\agent_multiplayer\screen_countdown.png
   ORTX --track work\MAP1.scrm --autopilot --frames 230 --screenshot work\agent_multiplayer\screen_go.png
   ORTX --track work\MAP1.scrm --autopilot --frames 600 --screenshot work\agent_multiplayer\screen_driving.png
   ORTX --track work\MAP1.scrm --input-script tests\wall_reset.txt --frames 1260 --record work\agent_multiplayer\wall_reset.mp4
   ```
   Look for: car 1 on the grid, camera about 8.6 m behind and 2.6 m above it, looking ahead
   along the car; the controls hint at 62 % height (frame 60, `--player` only); a big yellow
   "2" at 30 % height (frame 100 = race clock -1.33 s); green "GO!" (frame 230 = +0.83 s);
   at frame 600 (+7 s, about 200 km/h on the HUD) no banner, the car on the road, the HUD
   (speed, gear, lap 1/3, position) following the player's car, wheels turning and steering,
   brake lights when braking, the camera smooth (no jitter, no snapping). Wall / reset video:
   the car scrapes the left edge from 2.9 s without going through it, stops, is put back on
   the road at 9 s facing along it, hits the right edge at 13.8 s (150 -> 39 km/h), reset at
   17 s. Interactive: `ORTX --track work\MAP1.scrm --player` with keyboard and pad (steering
   feel, handbrake drift, R reset, Esc).
2. Host + client windows side by side (two windows: needs the GPU to itself):
   ```
   start "host"   ORTX --track work\MAP1.scrm --host 127.0.0.1:27611 --autostart 2 --autopilot --width 960 --height 540 --frames 1500 --screenshot work\agent_multiplayer\mp_host.png
   start "client" ORTX --track work\MAP1.scrm --join 127.0.0.1:27611 --autopilot --width 960 --height 540 --frames 1500 --screenshot work\agent_multiplayer\mp_client.png
   ```
   (both windows open centred: move one aside). Look for: host "WAITING FOR PLAYERS / 1/7 IN -
   STARTS WITH 2" until the client is in, the client "CONNECTING..." then "WAITING FOR THE
   HOST TO START" for a moment; both countdowns change digit at the same moment; players bar
   "P1 YOU   P2 0MS" (host) and "P1 HOST 0MS   P2 YOU" (client); name tags: yellow "P2" over
   the client's car in the host window, red "P1" over the host's car in the client window;
   remote cars move smoothly (no stutter, no jumps) and the AI cars in the client window run
   like the host's. Closing the client: the host logs "left (goodbye)" and the AI takes car 2.
3. 15-second videos (rule: `--frames 900 --record <file>.mp4 --width 1920 --height 1080`,
   into `docs\videos\<YYYYMMDD_HHMM>_multiplayer_<what>.mp4`):
   ```
   ORTX --track work\MAP1.scrm --autopilot --frames 900 --record docs\videos\<YYYYMMDD_HHMM>_multiplayer_player.mp4 --width 1920 --height 1080

   start "host" /belownormal ORTX --track work\MAP1.scrm --host 127.0.0.1:27611 --autostart 2 --autopilot --sim-only 40
   ORTX --track work\MAP1.scrm --join 127.0.0.1:27611 --autopilot --frames 900 --record docs\videos\<YYYYMMDD_HHMM>_multiplayer_client.mp4 --width 1920 --height 1080
   ```
   The first: countdown 3-2-1, GO!, 12 s of chase-camera driving. The second: the client's
   view of a network race (the host runs headless, so only one process uses the GPU): P1 name
   tag on the host's car, players bar, AI interpolated from the host. Caveat: in a network
   session the race clock is real time, not 1/60 s per frame; if the recording runs below
   60 fps the video is sped up. Check: the client log's race clock at the end should be about
   15 s minus the lobby / countdown wait.

## Merge notes

`git merge-tree --write-tree feat/multiplayer <branch>` at 03:00 (feat/multiplayer 44b9b58):

| Branch                         | Result                                                        |
|--------------------------------|---------------------------------------------------------------|
| main (babfadf)                 | clean                                                         |
| feat/physics (03d06d6)         | conflicts: src/main.cpp, src/ScreamerScene.h, src/ScreamerScene.cpp |
| feat/rt-reflections (22302b5)  | conflict: src/main.cpp (usage text)                           |
| feat/original-hud (1280a47)    | clean                                                         |
| feat/track-variants (fef13f3)  | clean                                                         |
| feat/effects (52026b2)         | conflicts: src/main.cpp, src/ScreamerScene.cpp                |

Resolutions:
- feat/physics, main.cpp: keep both (`crashTest` option and parsing; the race block, then
  physics' `--sim-only` block with `if (race) return race->RunHeadless(...)` first). The
  `simOnly` option and its parsing are identical on both sides. Drop the `--sim-only` line
  from `RaceUsage()` (physics' usage has it).
- feat/physics, ScreamerScene.h: keep physics' CarState fields and add `external` and `rot`.
- feat/physics, ScreamerScene.cpp: `ResetSimulation`: `ResetCollisions();` then
  `if (onReset) onReset();`. `Step`: physics' `paths_[c.path]` plus `if (c.external)
  continue;` in both loops. Update loop: physics' `Advance(dt)`; move `if (onStep) onStep(dt);`
  to the start of `Advance` (ScreamerCollision.cpp) and skip external cars in `PlaceCar` and
  the contact response (see "Fit with feat/physics"). Chassis: take physics' version
  (`c.pos/fwd/right/up`), keep `if (!c.external) XMStoreFloat4(&cars_[k].rot,
  XMQuaternionRotationMatrix(chassis));` for the network, and have `RaceSession::ApplyDriveState`
  / `ApplyRemote` set `c.fwd/right/up` from `rot`. Then delete `RaceSession::Contacts()`.
- feat/rt-reflections, main.cpp: usage text: take theirs and keep
  `std::printf("%s", RaceUsage());` after it.
- feat/effects, main.cpp: keep both `Options` members, both usage tails (+ `RaceUsage()`),
  both shutdown calls (`if (race) race->Shutdown();` before `effectsRenderer.Shutdown();`).
- feat/effects, ScreamerScene.cpp: take effects' `TyreContact` block (it replaces the smoke
  emitters, so this branch's `chassis.r[2]` smoke-velocity fix goes away), but for external
  cars use the chassis axes and the car's own velocity instead of the racing-line frame
  (`f.fwd`, `Curvature(paths_[k], c.s)`): e.g. `fwd/right/up = chassis.r[2]/r[0]/r[1]`,
  `vel = fwd * c.v`, `alpha = c.slip` (+ steer for the front wheels).
- feat/original-hud: merges cleanly; `race->BuildHud` draws the plain race banners over the
  original HUD. To finish it, the original HUD should take `RaceSession::HudInfo()` (data,
  src/RaceHud.h): its start lights from `countdown` / `Go` (they currently show green for the
  first two seconds of scene time, and the scene time stays 0 during the countdown), and
  `DrawRaceHud` should then skip the banners the original art covers. Players bar and name
  tags stay as they are.
- main: clean. Its brake-light minimum on-time is for AI cars only; the player's lamps come
  from `DriveState::braking` (could get the same hold).

## Known issues / left

- Not seen on screen yet (GPU rule of this run): countdown / GO banners, lobby, players bar,
  name tags, two windows, interactive keyboard / pad driving (the chase camera and the HUD
  were seen in the pre-crash renders).
- The FINISHED banner keeps the position at the crossing (2 in the pre-crash render) while
  the corner HUD shows the live ranking (1 a moment later): see the ranking note below.
- Car-to-car contact is a minimal placeholder (two circles per car, impulse with restitution
  0.3), to be replaced by physics' solver. Two players resolve their contacts each against
  the other's delayed image (100 ms, about 5 m at racing speed): side-by-side rubbing between
  players is approximate.
- The autopilot has no traffic manners: two autopilots on converging lines rub (tests only).
  It laps 8-12% faster than the AI (the arcade model's grip 27 m/s^2 vs the AI's 22): balance
  left for later.
- The arcade model's walls are the road-extent estimate (from the track triangles), not the
  real geometry; physics' wall contacts come at merge.
- A player who crashes (no goodbye) leaves a car frozen on the track for the 5 s timeout; the
  AI then takes it from there. If the host quits, clients continue offline with their own AI
  (no host migration).
- In a network session the race clock is real time even with `--frames`: a recording slower
  than 60 fps gives a sped-up video (see the deferred video caveat).
- No NAT traversal, encryption or authentication; the track check hashes the racing lines.
  Up to 7 players (the protocol carries pings for 8 slots).
- The scene's position ranking compares each car's progress from its own grid slot (as
  before for the AI): near the line the position can flicker between neighbours.
- `--host PORT` without an IP binds all interfaces (Windows Firewall prompt on first use);
  only 127.0.0.1 was tested here.

## Progress log

- 2026-11-29 00:27: plan created; baseline built; screenshot readback fixed for 800 px wide
  windows.
- 00:50-00:55: rendered checks of the pre-crash build at 800x450 (files in
  workgent_multiplayer: sp_autopilot_10s.png, sp_autopilot_race.log /
  sp_autopilot_race_end.png, script_f330..f1170.png with an older input script); then the
  machine crashed at 00:56 (step checkboxes never updated).
- 02:34: resumed (rule for this run: no GPU use at all). Reviewed every uncommitted file: all
  complete (no truncated functions), builds with /W4 and no warnings. Committed unchanged as
  32e3fe7 "pre-crash working state". From the code: steps 1-4 were implemented; only the
  single-player renders above had been made (nothing networked).
- 02:35-02:54: `--sim-only S` (headless, same name / behaviour as feat/physics), `--host
  [IP:]PORT` (127.0.0.1 binds loopback only; a client of a loopback host binds loopback),
  `--net-sim LOSS,MS`, `--net-no-bye`, `--trace FILE`; HUD extras as data (`RaceHudInfo`,
  src/RaceHud.*); mid-race join takes over the AI car of the slot; adaptive interpolation
  delay; `IDrivingModel::Reset(.., speed)` and `ApplyContact(.., dYawRate)` for physics.
  First results: autopilot 3 laps MAP1 40.44 / 37.93 / 37.51 s; wall / reset script OK;
  host + 1 client OK (countdown +1.0 ms). Host + 2 clients with timeout and rejoin worked but
  showed a clock bias of up to 5.6 ms (std 0.03 ms): packets were stamped when the frame loop
  polled, so the bias depended on the frame phase between processes. Fixed with a receive
  thread stamping arrivals; the simulated delay moved to the receive side (exact).
- 02:55-03:00: adaptive delay measured only when a new state arrives (it had climbed to
  300 ms for a car whose owner was gone); contact count debounced (0.3 s apart); timeout logs
  with the silence duration; README section. Host + 2 clients: clocks within 0.3 ms,
  positions within 1-2 cm of the owner's 100 ms earlier.
- 03:00-03:05: final runs with 44b9b58: pair (+ a wrong-track client, refused), lossy
  (`--net-sim 5,40` everywhere), autopilot laps on MAP1-6; merge-tree simulations against
  main, physics, rt-reflections, original-hud, track-variants, effects; plan completed.
