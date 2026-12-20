# Shared Destruction acceptance (#308)

## Goal and scope

Run the new native coverage together, then verify the classic races
independently. The reference for the latter is v0.11.1 on the owner's
locally generated installation. Both copies must use the same hashes
and settings. Keep all generated data, logs and captures private.

## Plan

Add a native batch suite for invented contacts, round outcomes, starting
positions, opponents, the five venues, physical debris, scoring and
playoffs. Run it in the existing Windows test job. Assemble the individual
topic branches in a private folder for local verification. Do not copy
changes into another contributor's working files.

Test the round clock, held start, simultaneous failure, following the
survivors, final result and restarting. The CPU reference runs will use
isolated output folders, the same car and course inputs, one process at
a time, and the project's existing safety checks. Compare complete physics
traces and every motion field apart from host time. Verify source hashes
before and after the runs.

Inspect the existing installer fixtures for a clean install and upgrade.
Record completed checks and remaining gaps. Live match control, venue
lighting, day and night footage, the complete tournament, and performance
measurements remain part of the integrated review.

## Initial local results

The private assembly passed all 12 MSVC suites with the production batch
file and no compiler warnings. It used the current opponent, stadium,
docks and circuit sources, including both circuit tests. The round tests
exercise the held grid through tick 360, equal-time eliminations, observer
selection, the final survivor, a draw, restarting and the largest field.

The first integrated build (SHA-256 prefix `9227cabcb0c2`) used the same
357 verified installed files as v0.11.1. Seven cars each ran forward and
reverse. All 14 complete physics traces matched the locally built v0.11.1
references byte for byte. All 10,094 motion rows also matched the published
v0.11.1 build after excluding host time. The published executable matched
13 of 14 binary traces. The remaining forward run already differed between
the published and locally built v0.11.1 executables. Its local reference
and this build both produced SHA-256 prefix `02d2193d7a87`, compared with
`16801cae5d96` on the published build. Keep the two baselines distinct.

The installer preflight verified the published archive, generated manifest
and payload, seven candidate runtime files, companion and recipe hashes.
The isolated clean install, upgrade, rollback and restore still need to run.
Repeat the classic comparison on the final integrated executable before
closing the issue. Private logs are under `work/308/20261220_180716/`.

## Integrated acceptance session

The candidate release build has SHA-256 prefix `51b58ee671a7`. All 13 native
suites passed, including the 12 Destruction groups. The final rerun included
the narrow detour around wrecks and fork logging. The Python CI modules
passed in two groups, 716 independent checks and 215 engine checks, with
no skips. In a separate preflight without a visible local CD an older sound
fallback check also failed on v0.11.1. With the local CD available in both
runs the sound checks passed and produced identical audio. No thresholds
changed. The installed selector and Destruction scripts passed 20 and 38
checks. A local harness passed 331 input checks with synthetic gamepad,
keyboard and mouse input. Physical controller feel remains unverified.

Five pairs of completed runs on this executable gave identical event rows
for the same roster, seed and rules. The two ten-car arenas produced 188 and
209 rows and nine eliminations each. The crossing produced 149 rows, with
all ten finishers on the same penalty. Requiring a knockout on those results
would have produced no winner. The split circuit produced 258 rows. Five
cars used each side of the fork. Seven reached the line. The first finisher
took 4,093 ticks plus 1,200 ticks for zero knockouts. The winner took 4,991
ticks with one knockout. The three-driver playoff produced 54 rows and a
single champion, with 82% damage against 91% at the time limit. A separate
tournament trial repeated a duel after each of four simultaneous failures
and reached a single opponent champion.

The full stadium recording agrees with all 138 shared events in the
simulation, including the last survivor at 23.567 seconds of competition.
Thirteen wheel discs detached. The solver counted 41 part-to-part and
234 part-to-vehicle responses, including 117 rim-to-vehicle responses.
A contact can require several responses. The active debris count reached
zero at the result. Inspect the private normal and quarter-speed captures
alongside the earlier pass-through example. Only written measurements and
the synthetic regression tests belong in the repository.

## Follow-up after the rim and glass review

The updated build has SHA-256 prefix `913d29a555ef`. Do not reuse the
first session's results as the new standings. Contacts with moving pieces
and corrected wheel spin can change an elimination. The Destruction suite
now includes the separate rim and fracture checks in the #298 plan.

The repeat runs agree on 1,283 rows. The arenas have 237 and 241 rows,
the circuits have 224 and 400, and the draw has 181. A separate pair of
18-second banked starts agrees on all 177 events. The full-field stadium
run releases 15 discs and 58 chips by the last elimination. All 169 shared
events through the result agree with the recorded race. Nine pieces are
still active at the finish. After the simulation continues they settle
and the pool empties. The dock run also drains to zero. A brake light
or a headlight breaks independently at its own position.

The field still splits five and five. The circuit winner still beats the
first finisher by 302 ticks, or 2.52 seconds. In the draw the first duel
ended in 25.542 seconds. Both finalists were disabled after 43.158 seconds.
Only that duel restarted. One opponent won the rematch at 19.658 seconds.
The other seed and earlier player-win trial remain separate evidence.

Private footage includes a slow-motion comparison of the two lenses,
the windshield after a second hit, and two other cars in side and rear
collisions. All shared events matched the corresponding simulation in
the daylight orbit (161), night orbit (149), side (108) and rear (112)
views. The 1,280 by 720 stadium recording ran at a median frame time of
7.34 ms before contact, 23.62 ms in the opening pileup and 9.76 ms after
the result. The encoder and other local checks were running. Early and
late median process private memory measured 1,500 and 2,464 MiB in that
capture. Keep capture costs separate from unrecorded performance.

### Final checks on the updated build

The release build passed all 13 native suites, 931 Python tests with
no skips, 58 menu checks and 331 input harness checks. In an isolated
installation the clean setup, upgrade from v0.11.1, rollback and restore
succeeded. All five profile markers survived. The comparison repeated
400 checks per build for saved state. All 357 installed payloads kept their
hashes. The same 14 local traces and 13 published traces match, with
10,094 motion samples identical to both references except for host time.
The published difference described above is unchanged.

Review the five venues, crash close-ups, earlier scoring tests, draw,
timings and the proposed changes privately under
`work/m8-opening/review/index.html`. The two rules and the visual changes
await the maintainer's decision. Nothing in this session publishes a build.
