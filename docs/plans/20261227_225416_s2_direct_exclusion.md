# #392 | Verify direct hosting and joining exclusions offline

## Scope and evidence

Start at `c120c60` with the [#389 decision](../S2_MULTIPLAYER_SCOPE.md)
and its standalone preflight. The decision excludes Screamer 2 from
both direct routes. Check an existing S1 control, stale menu selections
and equivalent identifiers or geometry across games. Protect unrelated
single-player files. Keep relay routes, runtime protocol and eligibility
decisions outside this work.

## Verification

Use invented fields and temporary settings. Run the signed review's
native menu harness and argument preflight only. Check both host and
join refusals, settings and profile bytes, and exact generated request
fields. Do not start a session, open a socket or use player data. Report
test coverage and remaining limits.

## Checks

Extend [the existing CI suite](../../tools/test_s2_mode_boundaries.py).
The [direct session](../../src/Race.cpp) hashes path point counts and
positions. Reuse an invented scene at the same path for each roster and
replace only the fixed-width part names. Within each set, every byte
used by the path hash stays identical. Use SCRM v4 with two paths and
v5 with seven.

For each fixture request direct host with automatic start and direct
join. Keep driver zero selected while changing the other car first.
The [argument check](../../src/main.cpp) should reject both mixed and
all-S2 rosters before the menu script. The S1 control should reach
the script and exit there. Compare every temporary file before and
after each process, including settings, records and a ghost.

In the menu give both games the same saved layout ID in either order.
Both direct pickers should show only the remaining S1 layout, retain
the eligible car and emit no command on Back. Removing that last
eligible field should hide multiplayer. In a separate profile command,
combine a valid S2 slot update with each direct option. Check refusal,
compare the slot files byte for byte and reopen the saved slot.

## Results

With Python 3.12.6 and each reviewed executable selected through
`TSE_INSTALL_TEST_EXE`, run `python -B -m unittest test_s2_mode_boundaries`
from `tools/`. Both runs passed all 14 tests with no skips.

| Build | SHA-256 |
|---|---|
| Release | `147236814922bd236fba956726785cbceef02d9f767156a7b003369b97b8eb11` |
| Opt-in | `3b8f6067eae50948feda3c2ad46f89b129d1ca4bedbf5ce053c5910c74cb16d1` |

Per build, four S1 controls completed both script assertions and eight
foreign or mixed fields returned the roster error without running the
script. Every file comparison passed. Both layout orders gave the
expected pickers and blocked the ambiguous-only field. Neither direct
option could modify the saved S2 slot. The existing S1 controls kept
the expected host port, join endpoint, track file and car index.
Both repository privacy tests passed.

## Limits

The approved exclusion keeps the original network and serial choices
deferred. No peer, socket, relay or race was started. This covers
generated vehicle names and the frontend's ownership checks. It does
not authenticate arbitrary edited scenes or negotiate compatibility
between peers. Keep #392 open for #389, #373 and any approved session
checks. Loopback and two-machine tests, minimum and full grids, traffic
impairment, authority, start, AI, contacts, departures, results,
divergence and rematches remain unverified. No engine or protocol edits.
