# Destruction arena match (#197)

## Goal and observation

This is an opt-in single-player addition requested by the maintainer. The original modes keep
their flow, handling, content, championship, unlocks, scores and recordings. No behaviour or
parameters are borrowed from another game. The starting rule is a simultaneous charge from
the perimeter. Only a terminal mechanical failure eliminates a driver. A stopped car can
still win. Resolve all contacts in a simulation step before counting survivors. If all the
remaining drivers lose their cars in that step, the proposed result is a draw.

In a local CPU check of the existing contact solver with equal invented cars, the two-car
start recorded two impact events for one collision. A ten-car start recorded twenty impact
events for ten pairs. The solver emits a record toward each body. Mechanical damage must
consume the authoritative contact step once. Mesh damage and breakup use the contact
information for both sides.

## Design

Reuse the native car and cockpit renderer and contact solver. Load the user's installed car
data locally, drop course geometry and substitute an independently built arena whose collision
faces match its walls. Place the cars using #299. All vehicles have an independent freely
steered state with collision feedback. Separate driver decisions from integration so that
the player and opponents use the same controls and vehicle limits. Apply #297 to the fixed
step and #298 to the matching displayed geometry. A wreck remains on the arena floor.

Offer the new mode separately from classic races. Keep live damage, remaining drivers and
the final result readable. Follow surviving drivers when the player is eliminated. Provide
a clean restart that clears the damage and debris as well as a way back to the menu.
Keep changes dormant when running an existing mode.

## Verification

Run the new native tests with invented events, including player and AI wins, stopped cars,
last-step ties, resets and independent input rates. Verify the grid, driving, controls,
opponent contacts, spectators and results with private footage from an installed roster.
Exercise pause, camera changes, player loss, restart and return to menu. Compare normal
classic headless traces against the released baseline and run the shared regression suites
before final acceptance. Keep actual game data and recordings local.

## First installed match

The first native build played ten installed cars at the stadium. Seed 1 reached one
survivor 25.142 seconds after release, with the player eliminated earlier. Seed 27
ended with two final failures at the same tick, and seed 399 with an opponent win.
The GPU recording and CPU run agreed on the first five knockouts and their ticks.
The private opening film shows the grid, tyre marks, sparks and physical detachment.
The first three automated duels all produced a simultaneous failure at tick 401.
This motivates a second duel playtest with different approach decisions in #300.

The game selector now offers a separate Destruction setup using the local roster.
It deliberately avoids saving the draft over the player's classic preferences.
A second release-configuration build includes the other two arena meshes. Test
arrival and restart paths through the front end and compare ordinary driving traces.

## Integration checkpoint

The #197 tree currently integrates the separate issue sources for local testing.
The selector and the Destruction script passed in the three-arena build. All 14
local classic control traces were byte-identical on the first arena integration.
The 12 synthetic suites in the first #308 assembly passed. Each new executable
needs a fresh check at the final freeze.

The dockyard and the banked arena both reached a last survivor with ten drivers.
The private quarry recording exercises menu selection, charges, automatic spectator
follow, pause and resume. Initial head-on duel tactics were too aggressive even
after a seeded feint. Braking based on the speed of an approaching rival produced
different match lengths and outcomes. One duel did not finish in 85 seconds.
Test a replay of a draw with fresh cars and a new seed after a 90-second limit.

For #304–306 keep venue gates separate from race logic, classify both proposed
rules from the same ordered finish and knockout history, keep disabled cars physical
and clear finished cars from the contest. Test both a five-second penalty and
one knockout for a win. Allow 30 seconds for the rest of the field after first
finish, with an overall limit of two minutes per lap. All choices need playtesting.

For #307 use the two-car arena path for every duel. Carry the bracket alone
across sessions. Start a new scene for the next pair, mapping their stable driver
IDs to the roster, and show the bracket before and after the fight. Consume a result
only once by its ticket, discard an interrupted attempt, and clear the whole
tournament on a return to the menu. Retain the completed result until continued.

## Rule selection and integration

A Split Run trial had the first finisher at 34.11 seconds with no knockouts
and the first knockout scorer at 40.62 seconds. The five-second trial left
the order unchanged. The ten-second choice rewards that attack while still
allowing a winner in clean fields. Keep one knockout to win as the harder
option. The maintainer asked for our recommendation for fun. Use the same
damage and gate sequence to show both classifications and review the choice.

For duels choose fresh cars, an immediate win for the sole survivor and a
90-second active driving clock. At the limit compare the two whole percentages
shown to the player. Equal damage or simultaneous failure repeats that pairing.
The HUD shows the timer and both meters. Check the last tick and tickets with
the bracket suite and watch a complete tournament.

Circuit finishers coast through the line without contacts and fade to let
later cars through. Count only drivers still racing in the HUD. Wrecks remain
obstacles. Spectator controls skip classified drivers. Recheck gates missed
after a hit on both routes, including an approach from the wrong direction.
Keep seeded traces of impacts, knockouts, gates, finish times and tickets.

## Standard race presentation

The maintainer found the first test clips visually too far from the standard
game. Compare the same camera and light on local releases. Reuse the installed
HUD painter for the original exterior instruments, three-second start signal,
and rotating radar. The map must come from the new barriers, never the source
course. Show active opponents and retain physical wrecks as hazards. Keep the
cockpit's own gauges. Preserve the existing text fallback without an atlas.
Check visibility of obstacles and the foreground at night, with day and night
frames for five venues. Keep any frames and comparison footage private.

## Playable build checks

The menu script made 38 checks and the selector made 20 against installed
content. A separate local CPU harness drove the real input polling code with
synthetic controller button transitions, keyboard and mouse for 331 checks.
Manually verify the feel on a physical pad separately. A three-driver playoff
recorded a bye, a semifinal, a final and a single champion. A second seed
produced four double failures and then one winner. The updated rim collisions
changed a repeat of the final to a 90-second win on damage, 82% against 91%.

The visuals use the installed start lights, exterior gauges, in-car instruments
and rotating radar artwork with geometry read from the new barriers. Private
clips show day and night, rim and panel collisions, cue timing, an early driver
loss, spectator changes and a complete tournament. The equipment and terrain
behind the rails do not affect the driving surface. The shared final checks
are recorded in the plan for #308.
