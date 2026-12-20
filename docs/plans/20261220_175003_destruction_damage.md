# Destruction mechanical damage and knockout credit (#297)

## Goal and scope

Give each car persistent, local match damage and a distinct failure
state. This is a new optional event. Its rules and tuning are original
design choices. They do not model an original-game mode. Leave classic
driving, career progress, records and the ordinary collision solver alone.

## Existing behaviour

The local solver emits two ContactEvent records for a car pair, with
opposite normals and possibly different speed changes. A wall emits one.
The normal closing speed is measured before the impulse. The scene
merges substeps, accumulating impulses and keeping the strongest contact.
Visual damage alone does not determine whether an engine runs.

## Design

Use an opt-in state per match. Take each simulation step's contact batch
and pre-impact poses and velocities. Collapse duplicates before deciding
which contacts are new. Resolve both sides, scaling by normal closing
speed, direction and region in the actual footprint. Carry separate
steering and drive losses until restart. A stopped car is still eligible.
Only terminal failure disables it.

Track recent pushes in simulation time for wall and chain credit. Keep
the responsible driver distinct from the victim. An unassisted crash
does not earn a knockout. Resolve all contacts before publishing losses,
so a simultaneous final elimination leaves no survivor. Return only the
current step's new impacts to the visual damage system. Match outcome,
menus and rendering stay with the caller.

## Rules used in the prototype

Each unordered pair and each car's wall contact rearm after more than
0.30 seconds apart. A scrape cannot start a mechanical hit. Continued
scraping keeps an existing hit latched. Preserve the strongest geometry
and each participant's own impulse in the visual events.

Measure the struck region in the actual footprint and the sliding speed
at the contact point, including yaw. For normal closing speed v in m/s,
the base loss is v × (0.003 + 0.0007 × v). Scale by 0.82 at the reinforced
nose, 1.05 at the rear or 1.20 at the side. The sliding correction ranges
from 0.45 for grazing motion to 1 at perpendicular incidence. Front hits
reduce steering most and rear hits reduce drive most. A direct 20 m/s
hit costs approximately 28% at the nose and 41% on the side. The damage
limit is 100%. Engine and steering inputs then have zero authority.

Credit the other live driver if they approached the contact at least
half as fast as the victim. A stationary obstacle earns no credit.
A shove closing at 5 m/s or more with the other car approaching over
1.5 times as fast establishes a push for 1.50 simulation seconds.
An aligned secondary impact within 60 degrees carries that driver's
credit through a wall strike or another car without renewing the
original expiry. Use the strongest shove in a tick. For multiple
finishing blows, choose the largest loss and break ties in ordered
slot-pair order. A reciprocal head-on knockout can credit both drivers.
A rammer's own unassisted failure awards no point. The caller reads the
remaining count only after the batch. Zero survivors is distinct from
one, and no player slot has special protection.

## Verification

Build a standalone CPU test under the private work directory with MSVC.
Use invented poses and contacts for direct and glancing collisions,
continued contact and repeated taps, wall pushes, chains, assisted and
unassisted losses, simultaneous eliminations, a stationary car, restart
and player/opponent parity. Replay the same steps at different render
rates and vary event order. Full mode wiring, installed play and ordinary
trace comparisons are separate integration checks.

The standalone MSVC C++17 build passed at warning level four with
warnings treated as errors and release optimisation. Synthetic cases
covered reciprocal and one-sided input, sliding and contact latching,
front, rear and side damage, repeated separated blows, position swaps,
multiple simultaneous losses, wall and chain credit, expiry, an
unrelated rebound, play continuing after a player loss and a restart.
A three-second sequence at 120 simulation steps per second produced
identical individual losses, control multipliers, knockout records and
survivor at 24, 30, 60, 120 and 144 rendered frames per second.
