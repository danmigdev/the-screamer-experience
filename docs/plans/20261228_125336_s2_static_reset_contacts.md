# #372 | Distinguish stationary placement from moving contacts

## Goal and prior measurements

The [mixed-grid control](20261228_124138_s2_mixed_wall_progress.md) left
58 synthetic laps with no local velocity or impulse after placement.
In 54 rows both bodies had zero recorded linear and angular velocity.
In four the other body moved. Silent suspension passes clear temporary
velocities and report no events. Neither the final pose nor the event
list can establish whether a moving vehicle contributed.

## Investigation

Use the existing synthetic scene and real fixed step privately. Compare
the gap before manual placement, motion before the solver and impulses
across the entire step. Determine whether the retained ordinary solver
state preserves this distinction even after suspension settling. Reject
ambiguous or pre-existing contact, incoming, opposing and angular motion,
and any case where a different car could supply a shove. Check substeps
and grids with more than two vehicles. Stop at evidence if this cannot
be isolated without changing the solver or adding work to ordinary steps.

## Verification

Compare mixed-grid and candidate results on invented geometry in both
Windows configurations, including direction, wrap, acceleration, clear
placements, unrelated motion and repeated samples. Check that the only
intended difference is the local accounting of stationary forward
separation. Add durable controls if a correction is justified. No
original data, media, rendering or external services are needed. Neither
the intended original recovery rule nor physical device response is
known from these controls.

## Resulting rule

The scene still holds all old poses at the start of the first driver
step after a local manual reset. Before applying the new pose, require
zero linear and angular motion throughout the grid and a strictly
positive footprint gap between every pair. A touching pair elsewhere
can also transfer a displacement to the player. Remember the outcome
only for the existing placement check.

For vehicle separation, the player must have stayed stationary through
the contact pass. With all initial speeds and sideways velocities zero,
the scene chooses one substep before it moves the AI. A car that starts
moving then can still invalidate the check. The ordinary solver keeps
each incoming velocity and yaw rate unless it applies an impulse. The
silent passes zero a temporary copy and only copy the resulting boxes
back. Check the retained velocities and the car states independently,
reject any impulse across the step and reject a wall correction on any
other body. The latter could have pushed another car into the player.

Only the existing forward projection adjustment is extended. A retreat
still costs distance. The wall-only rule remains independent of other
cars. The new checks run inside the existing active reset branch, with
no additional solver work, per-step allocation or extra pose history.

## Results

- `tools/test_classic_driving.bat` passed 573 checks including the
  placement phase, a stationary three-car chain, opposing velocities,
  rotation and a retained impulse.
- A private CPU harness compared the mixed-grid revision with this
  candidate in release and setup configurations. It linked the affected
  sources to existing project dependencies and used the real reset,
  scene advance, collision, suspension and progress callbacks. The 234
  cases repeated exactly in each configuration. Across both slot orders
  the 408 reported contacts and checked object sizes matched the baseline.
- In the earlier 168 cases, 50 additional stationary corrections (42
  mixed and eight vehicle-only) now preserve the earned lap and queue.
  The two-frame trace comparison in each configuration found 118
  byte-identical pairs. The other 50 changed only the local driver's
  second progress sample. The separate 76-case boundary matrix retained
  all 84 observation rows.
- Of the 66 added cases, 14 corrected forward distance and 52 retained
  the prior result. A stationary AI reproduced the problem. An AI
  starting to move during the same step did not qualify. The controls
  also included three-car chains, motion away from the player, opposing
  motion, sideways velocity, yaw, contact before reset, a moving third
  car and an impulse on a different body.
- The 58 eligible stationary controls without acceleration retained
  zero new distance for 16 further steps. All 18 acceleration controls
  matched their clear-grid counterpart. The first 0.94 mm counted
  immediately and crossing the remaining 30 mm earned one lap.
- An independent release check of 540 stationary sequences in grids of
  two to ten cars found no forward drift over 18 steps. In 24 paired
  controls with 1 to 12 mm of initial clearance, suspension expansion
  also separated stationary cars without any reset. The same separation
  occurred when the player was reset to the same position.

## Limits

The evidence identifies stationary displacement on the placement step.
It cannot establish that the reset itself caused each overlap. Ordinary
contact without a reset retains its previous accounting.

A separate near-finish test found later suspension corrections outside
that first step. With a stationary pitched partner, eight of 24 reset
cases earned about 2.1 mm after placement and finished from 2 mm short
on step 19 or 29. The 16 level or already settled controls had no credit
through step 30. All 24 no-reset controls matched the prior result.

Eight of the earlier 58 lap credits remain. In four, a different car
also received a wall push. The other four involved a moving car and
multiple substeps. Six of these eight finished the race. Their proper
accounting needs separate evidence. The checks use synthetic poses and
include a controlled scene-driven opponent. They do not measure original
contact rules, installed tracks, restart or replay fidelity.
