# Generated S2 coverage preflight (#399)

## Scope and observation

Phase 3.10 requires complete installed CPU and HD coverage, deterministic comparison and a distinction between smoke checks and completed races. The available developer index describes generated layouts, car IDs and sets. There is no native S2 installation receipt. This change only verifies that generated selections cover an independently supplied expectation.

## Design

Inspect the current content index writer and private developer example. Use generated identifiers and an independent expected catalogue. Enumerate missing, duplicate, foreign and invalid selections with counts. Reject incomplete or ambiguous coverage. Do not infer game restrictions, alter selectors or run a game.

## Verification

Run the new checker on invented indexes with complete and defective matrices. Register the tests in the public CPU suite. Report what can be verified locally and leave installed application acceptance open.

## Implementation

- `python -B -I tools/s2/s2_coverage.py INDEX --expected EXPECTED.json --report QA.json` compares the generated version 1 content index against a separately supplied catalogue. The owner provides the generated IDs as `{"tracks":["s2_cobalt"],"cars":["s2_one"]}` for this invented example. The Cartesian product is the requested test matrix. Explicit `pairs` entries such as `[["s2_cobalt","s2_one"]]` can replace the product when an independent inventory defines the intended cases. No unlock rules are inferred.
- Check both game lists, track and car records, model sets and SCRM model owners in order. Relative paths resolve from the index. Require matching HD declarations and sidecars. `--require-hd` makes every missing HD pair fatal. The report includes input SHA-256 values, planned and available case counts, invalid and foreign pairs, duplicate occurrences and missing pairs. Counts are diagnostic categories and can overlap. A passing preflight establishes file references and selection coverage only.
- Each valid selection identifies its layout, car, set file and zero-based owner. Installed results stay explicitly unattempted. The tool does not launch a game, compare traces or claim completed races. Actual installed CPU and HD runs, tier integrity, receipt reconciliation, final state and replay validation remain open.

## Evidence

Base `c8bc9ae`, Windows, Python 3.12.6. From `tools/`, `python -B -m unittest test_content_index test_s2_coverage test_no_local_paths` passed 25 tests including nine new synthetic tests, zero skips. They exercised missing and duplicate records, explicit pair lists, model ownership, wrong references, HD requirements and failing process status. `git diff --check` passed.

For the private developer smoke index, derive the expected first day layout independently from the declared track inventory. Use the complete team and model identities from the fleet verifier. All 20 declared choices matched the two generated model sets. Requiring HD exited 1 for the 20 unavailable HD choices. Supplying the full edition expectation from the track archive declarations and fleet identities exited 1 for 220 missing of 240 requested selections. These were expected negative checks on the one-layout development sample. The separate full generated matrix and installed acceptance remain pending.

## Full development index

The first twelve-layout index listed twenty cars but included the second roster on only one layout. Preflight found 130 available pairs and rejected the remaining 110 as missing. After the #352 exporter change, both rosters were generated for every layout. Against the same independent expectations, the final mixed index passed with `--require-hd`. All 240 planned pairs were declared exactly once, with 240 available HD pairs and zero missing, foreign, invalid or duplicate selections. The separate #379 ownership check passed on all 24 sets. No installed race was attempted by this preflight. Accessibility and progression restrictions remain open.
