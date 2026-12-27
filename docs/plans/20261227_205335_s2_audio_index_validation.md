# #394 | Validate reported disc indexes

## Goal and observation

The [first inventory](20261226_124041_s2_audio_inventory.md) measured the
English DOS metadata. The intake probe deliberately allows setup to continue
without optional disc audio. It can return a usable installation with an
invalid companion index. The inventory command currently exits successfully
for that invalid index, although a later sector validation error fails the
command. A direct call to the index mapper also accepts an invalid track
reference as if the requested audio were simply absent.

## Design

Keep the setup fallback and pinned media readers unchanged. Reject references
outside the supported audio range in the mapper. Make structural errors in
companion indexes fail the inventory command consistently, while preserving
the usable bank report and explicit missing slots. A missing optional track
must never resolve to the data track. Use only synthetic metadata and existing
invented test samples. No playback, source extraction or changes to the game.

## Verification

Reproduce the command exit and mapping gaps on invented fixtures. Test
damaged CUE and BIN lengths, missing and incomplete audio, and a valid
indexed companion. Guard against reading companion bytes. Run the existing
audio, intake, archive and repository hygiene tests with Python 3.12.
The [screen inventory](../S2_ORIGINAL_FLOW_INVENTORY.md) and #348 archive
checks do not determine actual in-game cue choices or audible loop behaviour.

## Results

On Windows, the new cases reproduced invalid IDs accepted by the direct
mapper and three damaged companion indexes with a successful command
status. A fourth damaged index previously discarded the whole bank report.
The inventory now returns 1 for all four and retains the bank with every
slot unavailable. Missing or partial optional music returns 0 and leaves
unavailable references unassigned. No companion image was read.

From `tools/`, Python 3.12.6 with `-B -m unittest test_s2_audio test_s2_media
test_s2_archives test_safe_scrdat test_no_local_paths` passed 61 checks with
no skips. The existing pinned intake modules and setup behaviour are
unchanged. No private listening test, game run, native build or additional
edition was involved. Actual cue selection, engine assignments and audible
loop behaviour remain open on #394.
