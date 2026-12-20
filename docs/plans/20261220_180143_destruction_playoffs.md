# Destruction playoffs (#307)

## Goal and scope

The requested direct duel tournament is a remaster feature. Existing
championship points, save progress and original race scripts stay intact.
Use stable entrant identifiers throughout a single tournament. Driver zero
is the player. A player eliminated in an early match can watch the other
duels or return to the menu.

## Rules

Accept two to ten entrants. Seed the first round in a power-of-two draw,
giving the first seeds the available byes. Expose both the byes and the
empty positions waiting for earlier winners. A bye advances a seed without
recording a victory against a driver. Every real match is one versus one.
Each attempt starts with two fresh cars at opposite arena positions.

Resolve the complete fixed step before advancing a survivor. After review,
limit a duel to 90 seconds of driving at 120 Hz, excluding the held grid.
If both cars are still running, the one with the lower damage percentage
on the HUD advances. Use the same truncated percentage for the decision
and for display. If both show the same number or both fail on one step,
preserve the pairing and start a fresh rematch. A sole survivor wins
immediately, including on the last tick. These timings are design choices
for this optional tournament.

## Implementation and verification

Store the bracket and presentation state independently of the scene and
the ordinary championship. A short-lived attempt identifier prevents stale
or repeated results changing the draw. Interrupting a match cancels its
attempt without changing its participants. A new tournament invalidates
any previous attempt, even if it starts with the same two drivers.

Use synthetic entrants in standalone native tests. Exercise every field
size, every possible champion, byes, a double failure, a stalemate, a
player victory, spectator progress, interruption, replayed results, restart
and return to menu. Scene wiring, poses, HUD and playtesting follow in the
integrated mode.

Check the tick immediately before the limit, the limit itself, and a
late decision. Test the percentage boundaries, double failure, displayed
ties despite different raw fractions, wins for either slot, the player
being eliminated on damage and the result flag retained by the bracket.

## Result

The standalone MSVC test enumerated 1,022 possible winner sequences for
fields of two through ten drivers. Every seed won at least one tournament
at each size. The test also rejected stale, duplicate and incomplete
results and exercised draws, rematches, interruption, leaving and restart.
An independent local CPU fixture composed this bracket with the starting
grid and mechanical damage candidates. Across 54 complete tournaments
and 1,320 starts, including interrupted attempts and both kinds of draw,
each pair started opposite one another with both damage records reset.
The first trial included two different paths to the same contact header.
Rebuilding in a single private source folder resolved this compile issue.
These checks do not cover the arena controls or the rendered bracket.

The revised 90-second rules passed the standalone MSVC suite and the
same 54-tournament fixture. The suite exercised ticks 0, 10,799, 10,800
and 10,801 with both survivors, either survivor and a double knockout.
A displayed percentage tie triggered a fresh attempt. A later one-point
difference advanced the correct driver with the damage decision recorded
on the completed pairing. A subsequent knockout left that record intact.
