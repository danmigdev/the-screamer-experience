# Radial starting grid for Destruction (#299)

## Goal and observation

This is a new local mode. The normal start in RaceSession::Init assigns each
driver a point along a racing line. Those lines do not describe an arena.
Use metres, a flat floor at world Y zero and the centre at the origin.
Read the footprint sizes from the cars actually taking part. Do not change
the classic starting positions, physics, records or tracks.

## Design

Place car centres on one ring, evenly spaced and pointing inward. Cycle
the player through the physical slots between matches and preserve car
order in the returned poses. A retry uses the same seed and match number.
Leave clearance for the entire footprint and the trailing camera. Reject
invalid or crowded starts as a unit. Check each swept route against the
playable disc and allow convergence in the common impact zone. Keep
controls, the common start signal and reset outside the pure geometry
builder so the same logic works for the engine and headless checks.

## Checks

Use invented footprints for duels, a full field, mixed sizes, changes of
seed, retries, swaps and invalid dimensions. Verify radial symmetry,
non-overlap, footprint coverage and inward sweeps. Inspect actual starts
by day and night, countdown and reset in the integrated game separately.

## Local results

The standalone C++17 MSVC build with /W4 and /O2 passed with zero
failures. The grid tests sample all four corners at seventeen positions
on each approach, rotate the player through every slot and check the
trailing camera, inward unit directions and both retry and seed changes.
The centre and perimeter clamp preserve camera height. The engine start
clock, actual models and day/night captures remain integration checks.
