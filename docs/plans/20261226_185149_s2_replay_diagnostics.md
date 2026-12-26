# #368 explicit S2 replay diagnostics

## Goal and evidence boundary

Exercise a local contemporary replay path for an explicitly selected S2 session. Verify actual engine capture, first and last poses, complete playbacks, re-entry and refusal of corrupt or incompatible recordings. The historical recording limits, original file format, camera ordering, controls and transitions require independent evidence from #364 and #367. Do not infer these from this developer path. Do not change S1 saves or gameplay, camera or lighting policy, ordinary command-line traces or game selection.

## Approach

Inspect the shared engine's existing replay operations, explicit profile command, installed-index verification and the prior private test workflow. Introduce opt-in storage with a bounded versioned format, complete ownership and content identity, safe refusal and repeatable playback. Preserve the integrated base and existing recordings. Keep any recorded material under ignored local test roots. No real profile, original program, desktop or graphics runs.

## Verification

Use invented native fixtures to exercise round trips, bounds, mismatched identities, failed writes, truncation, changed data and future headers. Build the actual engine and run explicit headless sessions on verified local content with fresh scratch directories. Compare capture and playback over all frames, first and final, and confirm ordinary traces and unrelated records are preserved where feasible. Document unmeasured behaviour and remaining checks below.

## What is known

The [single-race finish and repeat observations](../S2_ORIGINAL_FLOW_INVENTORY.md#single-race-finish-and-replay) cover the owner's local edition. Playback from the results overlay included the grid countdown. F1, F2, F3 and F4 selected distinct views. Esc restored the table, and Enter started playback again at the grid. A second run distinguished a delayed start from a faster one when choosing totals. The lap table had playback dimmed. A later relaunch still offered the earlier total. No original executable or recording format was examined for this change.

## Implemented developer path

See [local replay commands](../S2_LOCAL_REPLAY.md). The existing fixed-step S2 player probe already recorded in-memory poses and tested them at the finish. The explicit output option writes a separate stream only after that check. Each frame carries the race clock including countdown, the held or advancing scene time, all car poses, contacts and any moved props. The pack remains open for reading while its identity is in use. The importer validates size, version, checksum, pack digest, grid, counts, finite values, timeline and finish before returning a recording. The scene checks S2 surface ownership, model and slot. The stored SHA-256 binds the selected roster even if another pack has the same length.

The new output uses an exclusive temporary file followed by a no-replace rename. On re-open, the writer compares every recorded frame, car and event byte against its input. The separate headless player applies all recorded clocks through the full scene update and checks the position, axes, steering, wheel rotations, suspension and wheel heights for each car. The rendered path uses the same scene replay mechanism without starting another race. Fixed-frame review indexes the sampled clocks directly, including the first and final frames. The camera, lighting, original game files and S1 save format are unchanged.

## Results

Windows x64, MSVC C++17 optimized. The isolated engine compiled the changed translation units with the integrated P3 build's unchanged headers, objects, shaders and S2 setup resource. The P3-relative engine SHA-256 was `bc6832e8ccc7afc04ba0ac110aba9f06faae231ee501851a3391ab6baefb373c`. The P3 comparison executable was `ae5c24fd859dfaa0f5ae83fe3f7fdeba6fbab1844d491c9a1b090a8be0827b1b`.

| Private installed sample | Completed laps | Recorded frames | Car poses checked per playback | Independent reopens |
|---|---:|---:|---:|---:|
| CPU, second roster | 1 | 6,541 | 26,164 | 2 passed |
| Offline HD, first roster | 1 | 6,518 | 26,072 | 2 passed |
| Longer CPU run | 5 | 26,584 | 106,336 | 2 passed |

- Each complete capture also passed its in-memory check and exact byte comparison after writing. Twenty-four negative invocations covered car, slot and pack mismatch, overwrite attempts, conflicting profile arguments, changed payload, truncation and newer versions on all three recordings. Recordings and unrelated profile sentinels remained byte-identical. An additional unfinished race returned failure and published nothing.
- All four supported developer camera modes passed the complete headless scene traversal. The ordinary eight-second run and the existing in-memory finish check produced byte-identical physics traces versus P3. The separate player position CSV includes host wall time. Every other field matched over 6,541 rows, including all simulation clocks.
- `tools/test_engine_units.bat` passed all 24 native programs. The new invented-data tests include a ten-minute stream, valid-checksum structural corruption, first and last poses, event preservation, future versions, a changed same-size pack and refusal to overwrite. `tools/test_s1_replay.bat` passed 2,905 checks. Private evidence is under ignored `work/replay368/qa/check-b6s0mpr1` and `work/replay368/qa/standard-6frjjdqi`.

## Discrepancies and pending checks

The tool measures engine behaviour only. Its 60 Hz interval, 30-minute cap, explicit fresh file and independent process re-entry are developer choices. Original recording limits, capture interval, camera order and cut timing, blink phase and unusable-recording wording remain unverified. The historical table, F-key transitions, menu return and eligibility rules remain outside this path. No S1 blink or replay timing was adopted. The headless check does not certify screen framing or rendering. Visually compare grid, an early turn, a contact and the final frame separately. Use the recorded frame count for the last sample, then reopen the same run and compare its first frame. No desktop or GPU session was run here.
