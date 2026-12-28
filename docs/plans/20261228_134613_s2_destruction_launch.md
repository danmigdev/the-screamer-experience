# #390 | Direct Destruction eligibility across event formats

## Goal and evidence

The [owner's decision](../S2_MULTIPLAYER_SCOPE.md) excludes S2 from
Destruction while preserving existing S1 events and preferences.
The [earlier controls](20261227_220904_s2_destruction_refusal.md)
covered malformed venue options and profile isolation. The
[standalone checks](20261227_222622_s2_mode_decision.md) exercised a
direct arena request with a foreign field. A valid playoff and each
valid circuit rule also need an eligibility check before dispatch.

## Plan

Use invented scene headers and synthetic tracks in disposable homes.
Check valid standalone arena, playoff and combat circuit requests with
S1, renamed S2 and mixed fields. Include a missing model and check
whether a second choice or a default could silently substitute for it.
Verify the expected rejection point and unchanged saved data. Keep
controls offline and headless. Use a safe menu destination for option
checks before dispatch. Preserve supported S1 paths and independent
project packs. Add a focused regression if a missing boundary is
confirmed, and correct only reproduced behaviour inconsistent with
the decision.

## Verification

Run the focused checks against the Windows release and opt-in builds.
Record any skips, privacy limits, test destination and unresolved
behaviour. Use no game data, live peers, assets or public activation.

## Reproduction on the development head

The matching Windows release build at `18f9a44` accepted a synthetic
track containing model bodies 0 and 2, with model 1 missing. Selecting
model 1 for a two-car stadium contest swapped the empty slot into
first place, reported zero body triangles for the player, ran four
samples and returned success. The same selection on a track containing
only model 0 stopped with the existing missing-model diagnostic.
The loader grows the model array to the highest part owner. Array
size alone cannot distinguish a body from a vacant slot.

Check the models assigned after the player's swap. Use the existing
body-index check from the S1 rival grid. A playoff needs every entrant's
model before its first duel, including drivers with byes. Preserve model
reuse when a small roster supplies several cars. Ignore unused slots
and leave the S1 ready-model mapping and normal races unchanged.

## Result

The new [headless regression](../../tools/test_s2_mode_boundaries.py)
failed on the original release executable. The guarded builds rejected
a missing player in an arena, a missing opponent on a circuit and an
absent later entrant in a four-driver draw before a duel ticket was
issued. A repeated model and a reordered field with an unused hole
both ran. The earlier S2 namespace check still runs before scene load.
All ten event forms also have paired S1 and mixed-field parser checks
with an offline menu as the destination for accepted requests.

The Windows builds used a local incremental MSVC compile of
`DestructionMatch.cpp`, `DestructionHud.cpp` and `main.cpp`, with
the other objects and shaders from matching release and opt-in
builds. The twelve native suites in `tools/test_destruction.bat`
passed. The focused mode, relay exclusion and repository path tests
passed on both binaries, 20 per build with no skips.

For an additional comparison, use the test triangle bodies 0 and 1
with model 1 selected, one opponent, default seed, automatic driving,
music off, an absent cue and temporary settings, records and ghosts.
Run each event form with a synthetic mixed index. Compare the
`[destruction]` lines to the same unmodified executable configuration.
Run the playoff forms for 315 simulated seconds and the other formats
for 0.05 seconds to check startup. Replace the first body label with
an invented S2 vehicle label, then both, then use bodies 0 and 2
with model 1 still selected.

Each configuration preserved the S1 event messages in all ten
comparisons. All three two-driver brackets reached a champion by
the existing damage tiebreak at the time limit. The tickets, damage
scores and winners matched. Each configuration refused all 30
negative cases before a contest. Files in the disposable directories
remained byte-identical. These controls cover synthetic direct launches.
They leave full installed sessions, larger completed brackets, circuit
results and original multiplayer observations open. No network session
or original content was used.
