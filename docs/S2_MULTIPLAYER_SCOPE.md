# Screamer 2 multiplayer scope

**Owner decision for #389, Phase 3.08, 27 December 2026.** Keep original
local play under review and defer the original network and serial links.
Exclude Screamer 2 from all six standalone routes below for this phase.
Keep existing Screamer 1 modes available with their saved preferences.
The [decision](plans/20261227_222622_s2_mode_decision.md) leaves the
public Screamer 2 selector disabled. Deferred choices and optional
extensions earn no original completion credit.

## What the original established

In #345 (`S2_ORIGINAL_FLOW_INVENTORY.md`, Navigation), Right three times
from the first room destination and Enter revealed local, network and
serial choices. Enter on local showed stacked team selectors. Right moved
only the upper selection. Esc returned to the choices, then Esc to the room.
Settings included an untested multiplayer rival option. No link or
multiplayer race was started.

| Original choice | Phase 3 decision | Evidence needed for further review |
|---|---|---|
| Local | Under review in #391. A stacked picker alone cannot establish the race view. | Confirm each player separately. Try duplicate teams, locked cars, a missing second input and rivals off/on. Compare views, handling, pause, finish order, scoring, rematch and return across two clean profiles. |
| Network | Defer original link support, #392. | In a separately authorized isolated setup, record the available roles, driver limits, car restrictions, start conditions and result on both ends. Try an absent peer and cancellation. |
| Serial | Defer separately, #392. | Record setup and Back with no link. With a permitted pair, compare settings, start, interrupted link, outcome and return. Do not infer the network rules from this choice. |

For each completed test compare standings, unlocks and records before play,
after exit and after relaunch. Until measured, leave player limits, race
rules and persistence open. While deferred, verify each unavailable choice
cannot launch, open a connection or change the profile. Check Back returns
to the originating menu.

## Standalone modes and Screamer 2 exclusions

At `c8bc9ae`, [Frontend.cpp](../src/Frontend.cpp) requires a usable Screamer 1
(S1) field for the separate multiplayer and Destruction entries. Both start
S1 drafts using the selected track's cars. The [standalone races](../README.md#multiplayer)
use arcade handling by default with up to seven drivers limited by grid size.
They award no championship progress. Destruction is a separate single-player
contest. Keep both entries independent of Screamer 2 (S2) and World.

**S2 is excluded from every row.** Admit no S2 or mixed roster, car,
track or variant. No S2 driver, handling option, score or progression
is eligible. Run the S1 control, then try excluded content through
the menu, a stale selection and a direct launch. Require refusal before
creating a session, child process or contest. Check for no substitute car,
offline race, score, progression or save.

| Route | Existing S1 control to preserve | How to verify the S2 exclusion |
|---|---|---|
| [Standalone split](../src/SplitScreen.cpp), #391 | `--split-screen` runs two views via loopback host and client. Check arrows against WASD and a controller. Remove the controller and check input isolation. Esc closes both. | Try one S2 seat. Neither child should start. |
| Direct host, #392 | `--host` starts UDP. Enter or pad Start begins countdown. Verify AI in free slots. | Reject an S2 grid before binding, even with automatic start. |
| Direct join, #392 | `--join` takes the host endpoint. Check matching peers, a full grid and track mismatch. | Refuse an S2 client before taking an S1 slot even with matching path geometry. |
| Automatic relay, #393 | `--match` without a room groups compatible peers. The first hosts. Two trigger countdown by default. | Verify no cross-game pairing. Test cancel, unreachable relay and timeout separately. |
| Named relay, #393 | A room suffix groups names case-insensitively. Try different names and a full or started room. | Try identical names across games and a missing car. Require no fallback to automatic matching. |
| [Destruction](../src/DestructionMatch.cpp), #390 | `--destruction` uses installed S1 cars. Exercise arena survival, playoff advancement and penalty and qualifying circuit rules. | Try a mixed index, missing model and direct venue launch for each format. Verify separate results and unchanged S1 brackets. |

The [frontend](../src/Frontend.cpp) checks the S1 field at the selector,
in the picker and when building a standalone request. A missing selected
car stops that request before any settings are saved. For direct
`--track` launches, [main.cpp](../src/main.cpp) checks the
[scene part table](../src/ContentIndex.cpp) before dispatch. It refuses
unreadable tables and generated S2 car parts even in renamed scenes or
mixed fields. This check covers the project's vehicle naming convention.
It cannot establish the provenance of arbitrary edited scenes.

## Conditions for reconsidering an extension

- Require separate approval per row after the original inventory (#345),
  event rules (#364) and eligible fleet (#379). For original local play,
  require measured S2 handling (#369), legal team variants, rival limits
  and result rules. If a standalone extension is approved, propose arcade
  handling, two local drivers or two to seven network drivers capped by
  available grid slots, AI filling vacancies and finish order for that
  session only. Keep careers, unlocks, solo records, ghosts and replays
  separate. Destruction needs its own damage, scoring and roster review.
- [Race.cpp](../src/Race.cpp) hashes path point counts and positions.
  [Direct sessions](../src/Net.cpp) check protocol and track hash.
  The [relay](../tools/race_lobby.py) also groups by car count, laps and
  room. Require explicit agreement on build, game, edition, layout,
  lighting variant, eligible car per slot, grid, handling and race settings
  before starting. Change one field at a time and require refusal with a
  reason. Preserve S1 protocol v1. Exchange identifiers and session state
  only. A room name offers no access control.
- Check minimum and full grids, countdown, contacts, result agreement,
  departure, rematch and return on loopback and two private machines.
  Test both relay forms across separate controlled networks with delay,
  jitter and loss. Distinguish a refused start from S1's existing offline
  AI continuation after host loss during a race.

## Offline regression evidence

The existing selector, multiplayer and Destruction scripts passed 21, 31
and 53 checks with S1 alone and again with local S2 content present. The
printed host, join, online and split launch commands selected S1. These
checks inspect the menu actions without starting a network session.

With an S2-only development index and fresh settings, the application
entered S1 first-run setup. The [setup regression](../tests/menu/s2_only_setup.txt)
checks that screen and the absence of the seven launch rows there. Revisit
this expectation with the activation decision in #350 and #361.

### Evidence for the approved scope

The [offline regression](../tools/test_s2_mode_boundaries.py) checks
requests and option parsing with invented content. Each standalone row
below also has a negative test. Supplying the corresponding option to
an explicit S2 profile query must fail before a slot is created.
The [direct argument checks](plans/20261227_222622_s2_mode_decision.md)
use a menu script as a safe destination for accepted requests. They
exercise all six routes without starting a session.

| Route | Current evidence | Remaining check |
|---|---|---|
| Original local | Two selectors observed, S2 title disabled | Independent controls, views and race rules |
| Original network | Choice observed, S2 title disabled | Roles and linked play |
| Original serial | Choice observed, S2 title disabled | Setup and interrupted links |
| Standalone split | S1 field and selected model in the request | Seat eligibility and child startup |
| Direct host | S1 field, selected model and saved port | Grid agreement before binding |
| Direct join | S1 field, selected model and saved direct address | Session compatibility and refusal |
| Automatic relay | S1 request with a server and no room | Pairing, timeouts and cancellation |
| Named relay | S1 request with a room, direct address retained | Room matching and refusal |
| Destruction | [All ten event forms](plans/20261228_134613_s2_destruction_launch.md) reject mixed fields and missing assigned bodies. Synthetic S1 playoffs preserved their results. | Installed events, larger brackets and circuit results |

With one valid S1 field, a second layout containing an S2 car is
absent from the standalone choices. No eligible field means neither
standalone entry appears. Cancelling a changed draft or backing out
after a previously saved field becomes unavailable leaves the settings
bytes unchanged. A fresh process reads the saved track, model, laps,
port and direct address. Both relay forms keep the server out of those
settings. See the [verification record](plans/20261227_205318_s2_mode_boundaries.md).

The [ownership check](plans/20261227_215600_s2_standalone_ownership.md)
also tests duplicate identities, missing or conflicting membership
and a resolved pack path listed under two titles. Only unaffected S1
fields remain selectable. A synthetic installed launcher passed all
three offline control scripts with its saved settings intact. This
check uses the menu index independently of the direct argument tests.

## Remaining verification

Repeat [selector](../tests/menu/selector.txt), [multiplayer](../tests/menu/multiplayer.txt)
and [Destruction](../tests/menu/destruction.txt) with S1 alone and with both
games installed on the eventual release candidate. Confirm the synthetic
results with full installations and compare [saved values](../src/Settings.cpp)
after cancellation, refusal and restart.

[Relay tests](../tools/test_race_lobby.py) cover grouping and departures.
The [engine check](../tools/check_s1_multiplayer.py) exercises direct and
named-room loopback, including optional loss and delay. Add the unnamed
engine case and the exclusions above. All live network tests remain open.
