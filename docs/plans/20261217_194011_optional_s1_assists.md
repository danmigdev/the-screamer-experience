# Optional player assists for Screamer 1 (#66)

## Behaviour and scope

The original has no steering or braking assistance. Issue #66 records
the decision to keep both off by default. A code audit found that all
three old controls only saved flags. In particular, traction control
has no driving implementation. This is a remaster option, with tuning
chosen for this engine. No original program constants are needed.

## Design

Give each S1 aid a separate opt-in in the shared settings page. Preserve
the old fields in saved files without treating a placeholder selection
as consent to assisted driving. Hide the inactive traction control.
Pass the current front-end settings to local S1 race sessions only.
Leave the command line, network, replays and other modes alone.

Reuse the engine's pure pursuit and curve speed guidance on the
player's racing line. Bound the changes to steering and braking,
preserve deliberate countersteering and manual braking, and never
add throttle. Skip the grid, slow manoeuvres, loss of control,
autopilot, scripted input and end controls. Avoid the ordinary
autopilot's straight-line speed limit.

## Checks

Use invented settings, road geometry and inputs. Verify opt-in and
round trips, the visible menu choices, each assist separately, driver
overrides and unchanged unassisted inputs. Compile the race wiring
and run relevant native checks in a private settings directory.
The common regression covers the full build and trace comparisons.
Record evidence and any remaining gaps below.

## Result

The independent settings are `assists.s1_steering` and
`assists.s1_braking`. Both require JSON booleans. A missing or
malformed entry leaves that aid off. The selector's ASSISTS page
has those two choices and Back. The race takes its options from
the current front end. No extra profile or command-line argument
is used.

The steering aid suggests half the pursuit target, capped at 20%
of steering lock. It yields to stronger or opposing input. A
centred stick receives the same gradual correction as released
keys. The brake aid lifts off the binary throttle and uses 35% of
the planner request, capped at 80% of the current wheel-lock
threshold. Manual brake input wins. Below 5 m/s, while airborne
or out of control, and under the handbrake, the aids leave the
input alone. All percentages and this speed floor are remaster
design choices.

The native classic driving suite passed 358 checks. On an invented
90 m radius bend the planner requested turning and braking. After
ten 50 Hz steps starting at 63 m/s, the assisted low-grip car
turned into the bend and slowed to 61.365 m/s without wheel lock.
The same throttle input without help reached 64.023 m/s.

All seven engine unit programs passed, including the saved settings
checks for legacy flags, malformed data and all four combinations.
The CPU-only menu harness ran `tests/menu/s1_assists.txt` against
an invented local index with 15 checks passing. MSVC syntax checks
passed for the race and main program. Both repository path tests
passed. The integrated engine build and reference driving traces
remain part of the shared regression.
