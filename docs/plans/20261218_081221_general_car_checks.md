# View and contact checks for any car (#123)

## Goal and observations

Run the existing full-sphere pose and contact checks on one identified car at
a time. Keep both Shadow commands and their existing reports usable. This is
a developer tool change. The original game's behaviour and the local
generation stay unchanged.

I traced the export and the engine's model selection before changing the
checks. The export names the body from the archive member but assigns owners
consecutively, skipping absent members. The member number alone cannot select
an engine model. The first generation of the view checker identifies the
Shadow by name and the hub pivots read from the matching extraction. The
contact checker assumes its model is at index zero and follows that model at
every repetition of the model list in a ten-car trace.

The scripted crash locations are fixed in `ScreamerScene::SetupCrashTest`.
The original contact checker swaps model zero into each location in turn
with `--player-car`. In an AI-only run `--player-slot` has no effect, so
changing just the model argument would measure another car in the wall,
T-bone and side cases.

## Design and verification

Use the model member and exported runtime model slot together. Check the
body, hubs and source pivots before sampling or launching a scenario. Keep
the Shadow entry points. Exercise the same crash locations and repeated
models, leaving the contact thresholds, poses and clearance classification
intact. Document how to use the checks during body and mirror work.

Test with invented models, including missing members, reused names, wrong
slots, repaired pivots and repeated model slots. Compare the Shadow entry
points. Keep local samples and hashes under ignored scratch storage.
Record the checks and limits here before review.

## Implementation and first checks

`check_car_views.py` and `check_car_contacts.py` share a read-only check.
Exactly one body must match both the requested member and the owner's
slot. Its tyres and hubs must share four centres. Compare those to the
wheel pivots of the local member in model units. Repaired wheels can move
outboard on the same side, height and axle. The original Shadow entry
points delegate to these checks. The old contact command never took an
extraction, so only the new contact command verifies the source model.

The AI contact runner places the model at the same roles as before,
using the engine's existing swap when one of the slots is zero. For
two nonzero slots it passes `--crash-test-slot`. This option requires a
headless AI crash test and uses the same swap with a selected destination.
Each trace measures that role and its repeats at the model-list stride.

On the CPU-generated first track, the track, HD pair and source models
matched the generation receipt. The source-model reader and repair
module matched the recipe. The track was produced with the newer
exporter from the visual-quality group. The SCRM reader here only needs
the existing car parts.

A reduced CPU comparison used 128 by 72 pixels, both distances, all
elevations and poses, and a 90-degree azimuth step. The 264 Shadow views
had zero findings. The old and revised Shadow reports matched byte for
byte. The generic report added the member and slot and matched on every
other field. This tests tool compatibility, with no acceptance claim for
any car. The release configuration built successfully. All five legacy
contact traces and the JSON summary matched the earlier Shadow run
byte for byte.

The identity check accepted all seven matching models in the local pack
and refused 42 ambiguous pairings made in memory by duplicating a body
name. The engine rejected five invalid requests covering a missing crash
test, a nonnumeric slot, an out-of-range slot, a player race and a model
outside the pack.

The unrebuilt Tiger provided a negative control for #22. The same 264
views flagged 51 cases, including 29 with back-facing pixels and 22 with
component findings. In the contact runs the log confirmed the requested
model swap and all four scripted contacts. The unchanged 2 mm threshold
caught tyre penetration in the race (13.686 mm and 4.779 mm on the two
instances) and side case (10.597 mm), plus body penetration in the
T-bone (33.871 mm). The runner returned failure and retained the raw
traces. Classifying these findings belongs to this car's rebuild. No
geometry or driving change was attempted here.

The generic Shadow contact command passed all five cases, with every
trace byte-identical to the legacy baseline. The first 12 hexadecimal
digits of the SHA-256 digests were `09ae8944958f` (race),
`54f74c654da3` (rear), `6615ce46e7d9` (wall), `81dadc695b40`
(T-bone) and `ea040d7d44bf` (side). The reports matched after accounting
for the member and slot metadata and the generic name of the slot table.
The eleven input hashes remained unchanged.

All 113 focused tests passed, including nine new asset-free checks.
They cover the two entry points, repeated slots, rejected identifiers,
missing or ambiguous models, reused names, reconstructed wheels, the
contact threshold and missing contact evidence.
