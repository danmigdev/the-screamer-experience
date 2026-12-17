# Select alternate ordinary race props

## Goal and observation

For #32, the first normal grid in the original displays a temporary board. On fresh copies, the third and fourth private menu entries replaced that board with two different models in the same position. The last choice won and repeating it kept the model. The observed selection survived a retry and ended on exit. The related original picture checks identify the input order. This change covers local generation and selection of the ordinary layout only.

## Design

Read the alternate model columns from the supplied data. Preserve their order and the full placement sequence, including unsupported placements. Extend the SPRP sidecar to version 3 and keep native reading of the first two versions. Validate model indices and count relationships before exposing a layout. Select a model set before scene construction without reordering shared geometry or changing the special layouts. Create new pinned generation recipes and leave earlier versions unchanged.

## Verification

Exercise invented layouts, malformed data, alternate choices and legacy compatibility with focused Python and native checks. Generate just the prop sidecars for twelve private layouts from read-only extraction and shared track geometry. Check all supported indices and compare stable parts with the earlier output. Keep all generated data private. Full generation, integration and shared regression belong to the batch.

## Layout and replay decisions

The supplied model references resolve in all paired graphics archives. Each forward and reverse pair has the same ordered table. At the first normal grid, the second-column geometry corresponds to the wheeled object and the third to the box seen in the original. Store three consecutive blocks of mesh spans, one per source column. The model count covers all three. Every placement still names a row in the first block. Choosing a replacement adds the block offset only for the ordinary layout. A repeated choice keeps the same result and switching to the first block restores all original rows.

The replay review adds a requirement for an unambiguous layout identity. Keep the existing S1RP v1 and v2 encodings. Reserve layout IDs 4 and 5 for the replacement columns, preserving IDs 1–3 and their original fingerprints exactly. Include the replacement choice in the standing-prop fingerprint even when no placement has road support. Require matching selected data during scene setup and reject invalid IDs when loading or comparing recordings. Check these rules with invented recordings.

## Evidence

- Standalone CPU generation produced all twelve layouts twice with identical complete file hashes. Against the shared legacy v1 sidecars the placement and gate bytes, initial model spans, regular indices and source vertex fields remained unchanged except for local HD material indices. All model references resolved and both directions agreed on the definitions for each course.
- A private native check loaded the twelve v3 files, attached the HD tiles using the corresponding track images, then selected each ordinary model column and switched back. Every supported instance retained its source placement index. All regular replay fingerprints matched the legacy geometry, and both replacement choices gave distinct fingerprints on every course. The fifth circuit has no road-supported ordinary placements in either direction in the supplied baseline. Selection leaves those unsupported entries intact.
- The native scenery suite passed 196 checks and replay passed 2,861. MSVC also compiled the changed scene integration units. The focused Python group ran 91 tests with 88 passing and three engine-dependent tests skipped. Verified the challenge test fixture conversion independently with both legacy and current private inputs.
- After renaming the internal refill symbol and refreshing the source pins, the 37 relevant Python checks passed again. Verified both new recipe locks and confirmed only the generator and prop tool source identities changed. The twelve final sidecar hashes matched the first generation. GPU inference, whole-game generation and live replay playback remain integration checks.
