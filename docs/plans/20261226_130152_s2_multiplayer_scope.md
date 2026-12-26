# Propose multiplayer boundaries for Screamer 2 (#389)

## Goal and evidence

Phase 3.08 needs a decision per entry point before implementation. The #345
English DOS observations reach three choices and a stacked team picker.
They establish no linked protocol, grid size or race result. Use that
record and the project source at `c8bc9ae` to distinguish measured rules,
existing standalone behaviour and decisions for review.

## Approach and checks

Read the selector, launch, saved preferences, session, relay and Destruction
paths and their current tests. Propose eligibility, limits, handling,
scoring and persistence by mode. Give each route a concrete future check,
including rejection before launch and coexistence on mixed installations.
Check documentation links, issue coverage, whitespace and personal paths.
No implementation, gameplay, connections or tests that start the engine.

## Result

The [review proposal](../S2_MULTIPLAYER_SCOPE.md) separates three observed
choices from six existing standalone routes. It records provisional
exclusions and the decisions needed for admission. The current path hash
cannot identify an edition or roster. Direct track launches and stale car
selections need explicit negative coverage. No runtime enforcement is claimed.

Both repository path tests passed. Direct checks of these two new files
covered five path patterns, links, nine mode rows, issue references and
whitespace. The worktree contains only these documentation changes.

## Offline menu regression

The first application check with a development S2-only index stopped at initial setup. The exploratory selector assertions all failed because that screen was absent. Add a dedicated script to assert setup and absence of game launch actions. Check the existing three menu scripts against S1 alone and the mixed index with isolated settings. In the scripted harness the launch verb only prints a command line. No multiplayer services or remote peers are used.

The new `tests/menu/s2_only_setup.txt` passed eight checks with the one-layout pilot and again with all twelve S2 layouts, twenty cars and no S1 content. The existing selector (21), multiplayer (31) and Destruction (53) scripts passed with S1 alone, then the partial mixed catalogue, then the final mixed catalogue of 24 layouts and 26 vehicles. The emitted commands selected S1. Live connection, gameplay and persistence remain untested here.
