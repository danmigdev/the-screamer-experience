# Destruction opponent decisions (#300)

## Goal and scope

Give all drivers the same local arena policy, including the player's
slot during an automated run. Drivers should commit to reachable
attacks, break away from a jam and change tactics as the car weakens.
These are original rules for a new mode. Keep ordinary opponents,
career state and the original difficulty levels unchanged.

## Inputs and design

Use the common car footprint, pose, velocity, match damage and visible
arena boundary. Produce normal throttle, steering, brake and handbrake
inputs. Only the shared vehicle controller moves the car. Estimate
reachable turns using the controller's speed, steering and grip limits.
Project a moving target, prefer a clear run at its flank, avoid a fast
oncoming nose and route around wrecks. Give the first charge a short
commitment. Use deterministic choices from the seed to separate evenly
matched opponents, and time all manoeuvres in simulation seconds.

Track progress and contacts per slot. Recognise a prolonged push,
reverse away from obstructions and build distance for another strike.
Reassess after losing a target. A stopped car remains eligible unless
the mechanical damage state disables it. A circuit can supply its next
ordered checkpoint so attack opportunities stay on the current leg.

## Verification

Use invented car bodies and the #297 damage component in a standalone
CPU test. Check moving target lead, damage response, evasion, recovery,
blocked targets, repeatability, other AI targets, disabled cars, duels
and checkpoint constraints. Record the decisions and outcomes of seeded
matches in integration. Leave engine launches, installed matches and
comparison of ordinary opponent traces to the integration pass.

## Initial CPU evidence

The standalone MSVC C++17 test passed with level-four warnings treated
as errors. Three seeds gave a repeatable first charge from eight invented
slots. Rotating the same geometry through three driver IDs preserved its
target. The policy led a crossing car in both directions, evaded an
oncoming car when damaged, abandoned a disabled target and steered past
a wreck. An obstructed fixture began to reverse after about 0.85 seconds
including the setup ticks and resumed pursuit about 1.17 seconds later.
An invented two-car orbit triggered a change of tactics. The optional
circuit gate rejected attacks behind the car, outside its lane and beyond
the current gate, then accepted an opportunity on the same leg.

These are decision tests. They do not measure actual match completion,
wall clearance at speed or venue-specific navigation. The shared
controller and match harness provide those checks separately.

A circuit driver could reject an attack hidden by a wreck and steer directly
into the same wreck while following the gate. Apply the same lateral avoidance
to the fallback gate vector and test a clear gate before and after a blocked
approach. The gate remains mandatory.

A ten-driver Split Run trial showed a last-second turn into a blocked
corner and repeated reverse attempts. Cap the offset by the available lane
and retain up to 0.6 seconds of forward aim at speed. Repeating the same
field brought seven finishers instead of two. The car with a knockout won
on adjusted time. Test steering at 30 m/s on a narrow approach.
